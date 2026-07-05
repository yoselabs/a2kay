# Tasks — OKF type rename

Tests-first for the behavioral parts; the rename itself is a behavior-preserving mechanical refactor (guard: graph reindex node/edge counts unchanged; full `make check` green, no carve-outs).

## 0. Wire-mechanism spike (do FIRST — it gates every verb's param naming)

- [x] 0.1 Determine how the wire param surfaces as `type`. Try `entity_type: Annotated[str, Field(alias="type")]` on a verb and inspect the GENERATED MCP tool schema — does the property name come out as `type`? If yes, use that pattern everywhere (Python identifier `entity_type`, wire `type`).
- [x] 0.2 If FastMCP does not honor the alias in the tool schema, fall back: the param is literally `type`, and add `type` to ruff's `flake8-builtins` ignorelist in `pyproject.toml` (a naming-policy config, not a test carve-out). In those function bodies, never call the `type()` builtin. Record which mechanism was chosen in the change's design.md.
- [x] 0.3 Confirm (a test) that the emitted MCP tool schema for `create` (and one read verb) exposes the param as `type`.

## 1. Full-purity rename: kind → type (behavior-preserving)

- [x] 1.1 `core/schema.py`: rename `KindSchema`→`EntityType`; `RelationSpec.kind`→`RelationSpec.entity_type`; `child_kind`→`child_type` (in `composition()` keys, `valid_parents(child_type, …)`, docstrings). Keep `CheckName` etc.
- [x] 1.2 `core/uri.py`: `EntityURI.kind`→`EntityURI.entity_type` (and `build(kind,…)`→`build(entity_type,…)`, the regex capture-group name). Confirm the emitted URI STRING is unchanged (it embeds the value, not the word).
- [x] 1.3 `core/file_pattern.py`: `identify_kind`→`identify_type` (+ its alias in graph_indexer).
- [x] 1.4 `services/*` (graph_indexer, validation, ontology_store, jobs) and `routers/*` (+ `responses.py`): rename every classifier param/field/local to `type` (wire) / `entity_type` (code) per the D-D mechanism; response models expose `type`.
- [x] 1.5 Bootstrap YAML + templates: no `kind:` key exists, but rename any classifier vocabulary in comments; `describe`/intro emit `type`.
- [x] 1.6 Update ALL tests/fixtures to the new names (`type=`, `EntityType`, `entity_type`, `child_type`).
- [x] 1.7 Grep-verify: no `kind` remains as the classifier anywhere in `src` (incidental English "kind" should be effectively zero after lean-ontology — confirm).

## 2. Persist type: to frontmatter (tests-first)

- [x] 2.1 Failing test: `create(type="project", …)` writes `type: project` into the entity's frontmatter.
- [x] 2.2 `routers/entity.py` `create`: write `type: <type>` into the frontmatter it persists.
- [x] 2.3 Failing test: a `move` that changes the path-inferred type rewrites frontmatter `type:` to the new type; `update` leaves it untouched.
- [x] 2.4 `move`: rewrite `type:` on re-resolve. Confirm read/index still derive type from the PATH (authoritative), not from the stored `type:`.

## 3. type_mismatch consistency check (tests-first)

- [x] 3.1 Failing tests: present-and-disagreeing `type:` → `type_mismatch` finding (path wins); absent `type:` → no finding; agreeing `type:` → no finding.
- [x] 3.2 `core/schema.py`: add `type_mismatch` to `CheckName`. `services/validation.py`: add the check (mirror `id_mismatch`: compare frontmatter `type:` to the path-inferred type). Wire a default severity matching `id_mismatch`.

## 4. Verify

- [x] 4.1 `make check` green, no carve-outs. Behavior-preservation guard: reindex the real vault (or a fixture) and confirm node/edge counts are identical to pre-rename.
- [x] 4.2 No test-file leaks; tests use `tmp_path`.

## 5. Full-purity finish — residual `kind` names + reason strings (D-F)

Mechanical, behavior-preserving. Each sub-item updates definitions, all call sites, `__all__`, and tests/fixtures together; guard = `make check` green + reindex counts identical.

- [x] 5.1 Result models (`responses.py` + importers `ontology.py`, `discovery.py`, `admin.py`): `KindDescription`→`TypeDescription`, `DeletedKind`→`DeletedType`, `KindValidation`→`TypeValidation`, `KindLine`→`TypeLine`, `KindCount`→`TypeCount`; manifest fields `kinds_registered`→`types_registered`, `kinds`→`types`. Update `__all__`.
- [x] 5.2 Ontology verbs (`ontology.py`): `list_kinds`→`list_types`, `delete_kind`→`delete_type`, `validate_kind`→`validate_type` (function name, `@audited("ontology.validate_type")`, verb-registration list). This ripples into `test_mcp_surface.py`'s operator-verb invariant — update it.
- [x] 5.3 Error class: `UnknownKindError`→`UnknownTypeError` (`typed_errors.py` + raisers + `__all__`).
- [x] 5.4 Wire reason strings: `child_kind_not_permitted`→`child_type_not_permitted` (`_entity_helpers.py`), `composition_unknown_kind`→`composition_unknown_type` (`validation.py`), `unknown_kind`→`unknown_type` (`validation.py`), `wrong_kind`→`wrong_type` (`validation.py` `BrokenRefReason`). Update any test asserting these literals.
- [x] 5.5 Docstring/comment residue that means the entity classifier (`bootstrap/__init__.py` "kinds shipped", `audit_middleware.py:14` comment, `responses.py:385` "kinds are per-node folders", etc.) → `type(s)`.

## 6. `edge_kind` → `edge_type` (D-G)

- [x] 6.1 Rename `Edge.edge_kind`→`Edge.edge_type` (dataclass + `_SCHEMA_SQL` column + all reads/writes in `graph_store.py`), `graph_indexer.py` construction sites, `graph.py` (list columns / filters / payloads), `WalkEdge.edge_kind` (`responses.py`), and the `bootstrap/jobs/profile_regen.py` payload.
- [x] 6.2 Migration: add a guarded in-place rename mirroring the node one — `if "edge_kind" in cols and "edge_type" not in cols: ALTER TABLE edge RENAME COLUMN edge_kind TO edge_type` — and bump `SCHEMA_VERSION` 3→4. (DuckDB refuses to rename a column while secondary indexes exist, so the two `edge_by_*` indexes are dropped and re-created around the rename.)
- [x] 6.3 Failing-then-green test: an index built under the old column name migrates to `edge_type` without a full rebuild; reindex node/edge counts identical to pre-rename.

## 7. Finding family + `schema` disambiguation (D-H)

- [x] 7.1 Merge `Warning` + `Error` (`validation.py`) into one `@dataclass(frozen=True) Finding(check: CheckName, reason: str)`. `ValidationResult.warnings: tuple[Finding, …]` / `.errors: tuple[Finding, …]` (bucket carries severity). Update all constructors (`Error(...)`/`Warning(...)`→`Finding(...)`), `VaultReport.by_entity` typing, `__all__`, and every test/importer.
- [x] 7.2 Correct any prose/docstring conflating "schema" with the meta-schema (e.g. `TypeDescription` docstring "Schema-derived description of a type"); confirm `EntityType` / `entity_type` / `meta_schema` read as three distinct things. No mass rename of legitimate `schema: EntityType` locals.

## 8. Glossary anchor (D-I)

- [x] 8.1 `docs/glossary.md` authored (one canonical name per concept, spine-ordered). Done pre-implementation; the code renames above make the code match it.
- [x] 8.2 Final consistency pass: grep `src/a2kay` for the substring `kind` (case-insensitive) and confirm the ONLY survivors are the upstream a2effect `kind` (effect category) and the migration-guard column literals (`"kind"` in the node guard + `edge_kind` in the edge guard added in 6.2). Everything else is `type`/`edge_type`.

## 9. Verify (full-purity)

- [x] 9.1 `make check` green, no carve-outs (no new `flake8-builtins` allowance — `Finding`/`edge_type`/`*Type*` are not builtins). 668 passed, 2 skipped.
- [x] 9.2 Reindex a fixture vault; node/edge counts identical to pre-change (behavior-preserving guard for §6/§7). graph_indexer + composition + type-mismatch + migration tests green.
- [x] 9.3 No test-file leaks; tests use `tmp_path`.

## 10. Baseline spec-prose sweep (POST-ARCHIVE — separate mechanical commit, NOT part of this change's deltas)

- [ ] 10.1 After this change is applied+archived, in a separate commit, mechanically rename the residual classifier `kind`→`type` in the baseline spec prose (`openspec/specs/**`) — the illustrative `create(kind=…)` scenarios, `KindSchema` mentions, etc. — so the baseline docs match the code. This is a docs refactor, deliberately kept out of the delta-spec mechanism (~168 illustrative mentions).
