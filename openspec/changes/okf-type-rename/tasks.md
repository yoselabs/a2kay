# Tasks — OKF type rename

Tests-first for the behavioral parts; the rename itself is a behavior-preserving mechanical refactor (guard: graph reindex node/edge counts unchanged; full `make check` green, no carve-outs).

## 0. Wire-mechanism spike (do FIRST — it gates every verb's param naming)

- [ ] 0.1 Determine how the wire param surfaces as `type`. Try `entity_type: Annotated[str, Field(alias="type")]` on a verb and inspect the GENERATED MCP tool schema — does the property name come out as `type`? If yes, use that pattern everywhere (Python identifier `entity_type`, wire `type`).
- [ ] 0.2 If FastMCP does not honor the alias in the tool schema, fall back: the param is literally `type`, and add `type` to ruff's `flake8-builtins` ignorelist in `pyproject.toml` (a naming-policy config, not a test carve-out). In those function bodies, never call the `type()` builtin. Record which mechanism was chosen in the change's design.md.
- [ ] 0.3 Confirm (a test) that the emitted MCP tool schema for `create` (and one read verb) exposes the param as `type`.

## 1. Full-purity rename: kind → type (behavior-preserving)

- [ ] 1.1 `core/schema.py`: rename `KindSchema`→`EntityType`; `RelationSpec.kind`→`RelationSpec.entity_type`; `child_kind`→`child_type` (in `composition()` keys, `valid_parents(child_type, …)`, docstrings). Keep `CheckName` etc.
- [ ] 1.2 `core/uri.py`: `EntityURI.kind`→`EntityURI.entity_type` (and `build(kind,…)`→`build(entity_type,…)`, the regex capture-group name). Confirm the emitted URI STRING is unchanged (it embeds the value, not the word).
- [ ] 1.3 `core/file_pattern.py`: `identify_kind`→`identify_type` (+ its alias in graph_indexer).
- [ ] 1.4 `services/*` (graph_indexer, validation, ontology_store, jobs) and `routers/*` (+ `responses.py`): rename every classifier param/field/local to `type` (wire) / `entity_type` (code) per the D-D mechanism; response models expose `type`.
- [ ] 1.5 Bootstrap YAML + templates: no `kind:` key exists, but rename any classifier vocabulary in comments; `describe`/intro emit `type`.
- [ ] 1.6 Update ALL tests/fixtures to the new names (`type=`, `EntityType`, `entity_type`, `child_type`).
- [ ] 1.7 Grep-verify: no `kind` remains as the classifier anywhere in `src` (incidental English "kind" should be effectively zero after lean-ontology — confirm).

## 2. Persist type: to frontmatter (tests-first)

- [ ] 2.1 Failing test: `create(type="project", …)` writes `type: project` into the entity's frontmatter.
- [ ] 2.2 `routers/entity.py` `create`: write `type: <type>` into the frontmatter it persists.
- [ ] 2.3 Failing test: a `move` that changes the path-inferred type rewrites frontmatter `type:` to the new type; `update` leaves it untouched.
- [ ] 2.4 `move`: rewrite `type:` on re-resolve. Confirm read/index still derive type from the PATH (authoritative), not from the stored `type:`.

## 3. type_mismatch consistency check (tests-first)

- [ ] 3.1 Failing tests: present-and-disagreeing `type:` → `type_mismatch` finding (path wins); absent `type:` → no finding; agreeing `type:` → no finding.
- [ ] 3.2 `core/schema.py`: add `type_mismatch` to `CheckName`. `services/validation.py`: add the check (mirror `id_mismatch`: compare frontmatter `type:` to the path-inferred type). Wire a default severity matching `id_mismatch`.

## 4. Verify

- [ ] 4.1 `make check` green, no carve-outs. Behavior-preservation guard: reindex the real vault (or a fixture) and confirm node/edge counts are identical to pre-rename.
- [ ] 4.2 No test-file leaks; tests use `tmp_path`.

## 5. Baseline spec-prose sweep (POST-ARCHIVE — separate mechanical commit, NOT part of this change's deltas)

- [ ] 5.1 After this change is applied+archived, in a separate commit, mechanically rename the residual classifier `kind`→`type` in the baseline spec prose (`openspec/specs/**`) — the illustrative `create(kind=…)` scenarios, `KindSchema` mentions, etc. — so the baseline docs match the code. This is a docs refactor, deliberately kept out of the delta-spec mechanism (~168 illustrative mentions).
