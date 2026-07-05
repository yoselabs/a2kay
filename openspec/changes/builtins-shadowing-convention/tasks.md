# Tasks — Builtins shadowing convention

Behavior-preserving. Guard: `make check` green (now incl. the new ruff `A` rule, no carve-outs) + graph reindex node/edge counts identical. No delta specs.

## 1. `id` → `id_` (params/locals) + `entity_id` → `id_`

- [ ] 1.1 Wire-facing verb params named `id` → `id_: Annotated[str, Field(alias="id")]` (keep wire key `id`) in `routers/entity.py`, `routers/graph.py`, and any other a2kit verb. Internal callers switch `id=`→`id_=`.
- [ ] 1.2 Non-verb internal params/locals named `id` → `id_` (`_entity_helpers.py`, `entity_reader.py`, `_entity_attachments.py`, etc. — no alias needed, they are not wire params).
- [ ] 1.3 `entity_id` → `id_` everywhere it means the entity's OWN id (params/locals in `_entity_helpers.py`, `entity.py`, `validation.py`, `graph_indexer.py`, `admin.py`, jobs sample). Do NOT touch genuinely-qualified ids of OTHER nodes (`parent_id`, `source_*`, `target_*`) — those keep their prefix.
- [ ] 1.4 Model **fields** named `id` stay bare (already correct) — do not rename `.id` attributes.
- [ ] 1.5 Update all tests/fixtures: `id=`/`entity_id=`→`id_=` for params, `.id` field access unchanged.

## 2. `format` → `format_`

- [ ] 2.1 `download` verb param `format` → `format_: Annotated[str, Field(alias="format")]` (`routers/entity.py`), wire stays `format`. Update callers/tests.

## 3. Residual `type` params + `ctx` facade → `type_`/`id_`

- [ ] 3.1 `services/jobs/ctx.py`: method params `type`/`id` → `type_`/`id_`; confirm the internal remap still emits wire `type`/`id` when invoking verbs over the spoke.
- [ ] 3.2 `mcp_resources.py`: params `type`/`id` → `type_`/`id_`.

## 4. Model fields revert `type_` → bare `type`

- [ ] 4.1 Revert the classifier **field** to bare `type` (drop any `Field(alias="type")` on the field) on: `EntityURI`, `Node`, `Hit` (search), `EntitySummary`, `EntityRef`, and every classifier field in `routers/responses.py`. Fix all `.type_` attribute accesses → `.type` (in `src` + tests). Verb **parameters** keep `type_`+alias — do NOT revert those.
- [ ] 4.2 Confirm: `EntityURI(type="project", id="85")` constructs; `str(...)` still `kay://entity/project/85`; response models serialize `type`/`id` to JSON with no alias.

## 5. Enable ruff `flake8-builtins`

- [ ] 5.1 Add `"A"` to `[tool.ruff.lint] select` in `pyproject.toml`. Run `uv run ruff check --select A src tests` — must be clean under groups 1-4 (params/locals quirked, fields bare). NO per-file-ignores. If `A003` unexpectedly flags a bare field, fall back to `select` adding `A001, A002` only and note why in design.md (scan shows A003 clean today).

## 6. Glossary

- [x] 6.1 `docs/glossary.md` Contexts section + `id` entry + updated Type/EntityType/naming-table/laws. Authored pre-implementation; code is made to match it.

## 7. Verify

- [ ] 7.1 `make check` green, no carve-outs (the new `A` rule passes; `type_`/`id_`/`format_` are not builtins).
- [ ] 7.2 Reindex a fixture vault; node/edge counts identical to pre-change. Confirm MCP tool schema for `create`/`read`/`download` still exposes params as `type`/`id`/`format` (aliases intact); frontmatter still persists `type:`/`id:`.
- [ ] 7.3 No test-file leaks; tests use `tmp_path`.
- [ ] 7.4 Grep: no bare `id`/`type`/`format` parameter remains (ruff A confirms); no `entity_id`/`entity_type` identifier remains except migration-guard literals; `edge_type`/`parent_type`/`child_type`/`parent_id` untouched.
