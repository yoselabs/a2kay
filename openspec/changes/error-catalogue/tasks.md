## 0. Before archive: rebase deltas onto earlier changes

- [ ] 0.1 Before archive: rebase the MODIFIED 'Create entity resolves file pattern from schema' (entity-crud) onto the text archived by entity-is-fields-and-meta (the delta already carries its substance, with `id_required`/`id_exists` as codes) — verify `openspec validate error-catalogue --strict`
- [ ] 0.2 Before archive: rebase the MODIFIED 'A link points at a kind its field accepts' (validation-service) onto the text archived by links-as-values (the delta already carries anchors, name judging and `ambiguous_ref`; the finding stays `link_target`, the code is `link_target_kind`) — verify `openspec validate error-catalogue --strict`
- [x] 0.3 Confirm the codes raised as `details.reason` by earlier changes — `server_owned_key`, `id_required` (entity-is-fields-and-meta), `attachment_name_collision`, `attachment_binary_as_text`, `lfs_missing` (attachments-behind-a-blob-store), `ambiguous_ref` (links-as-values) — each map per the design's mapping table
- [x] 0.4 Confirm the reasons main raises today map per the design's mapping table (re-aligned at bc1e6b4): `invalid_filter`, `bad_order`, `cursor_mismatch`, `bad_cursor`, `unknown_section`, `duplicate_value`, `parent_required`, `merge_conflict`, `index_drift` — verify `rg '"reason":' src/` lists no reason missing from the table

## 1. Shelf: a2effect 0.2.0 (tests first, in the shelf clone)

- [x] 1.1 Tests in `shelf/packages/a2effect/tests`: a concrete subclass without `code` fails at definition; `abstract=True` bases may omit it; a non-snake_case code is rejected; `to_envelope_dict()` keys are exactly `{code, message, hint, retryable, details, envelope_version}` with version `"2"`; `UnexpectedDefect.code == "internal_error"`; `codes(root)` returns every code and raises on a duplicate. Verify: they fail on 0.1.0
- [x] 1.2 Implement `code` enforcement, v2 `ErrorEnvelope`, `codes()`; mark the four kind bases abstract; README and changelog. Verify: the shelf's own gate green
- [ ] 1.3 While co-developing, point a2kay's `[tool.uv.sources] a2effect` at the local clone (`path=`, never committed). Tag `a2effect-v0.2.0`, then pin the tag in `pyproject.toml`. Verify: `uv lock` resolves the tag and the shelf guard passes
  - Done locally: the shelf change is committed on the shelf's `work/a2kay` branch (not pushed, not tagged); a2kay co-develops against it through an uncommitted `path=` override. Left for the owner: tag `a2effect-v0.2.0`, push, pin the tag here.

## 2. a2kay tests first

- [x] 2.1 Catalogue test (`tests/test_error_catalogue.py`): every `A2KayError` subclass has a code, all codes are in the design's catalogue list (a literal in the test), no duplicates, the consumer subset matches D-C2 (with `title_required` named `id_required`) plus `invalid_argument`, `internal_error`, `server_owned_key`, `attachment_name_collision`, `invalid_filter`, `bad_order`, `cursor_mismatch`, `unknown_section`, `duplicate_value` and `vault_locked`
- [x] 2.2 MCP catalogue test (`tests/mcp/test_every_error_is_catalogued.py`): drive every MCP tool into each failure path it has (unknown type, missing id, id collision, bad format, bad cursor, another query's cursor, unknown `where` field, bad order, unknown section, stale `version`, unparseable file, blocked validation, forced untyped exception) over an in-process FastMCP client; assert each result is `is_error`, carries an envelope v2, and its `code` is in the catalogue
- [x] 2.3 Replace the v1 snapshots in `tests/test_preservation_surfaces.py` and `tests/test_fastmcp_server.py` with v2 key sets and a frozen `{class: (code, kind)}` table
- [x] 2.4 Version-conflict tests (file store, memory store; update, delete, move — update already returns `current` on main, delete and move do not): `details` = `{expected, actual, current}`, `current.version == actual`, canonical file unchanged, no new file anywhere under the vault; retry with `current.version` succeeds
- [x] 2.5 `entity_unreadable` tests: read and update of a file with an unclosed fence, a non-mapping frontmatter and conflict markers each fail with `entity_unreadable{ref, cause}`; file bytes unchanged
- [x] 2.6 Validation tests: two blocking findings return `validation_failed` with both; only `link_target` findings return `link_target_kind` with its details
- [x] 2.7 Spoke test: a job reading a missing entity over the spoke catches `NotFoundError`; a stale `version` update raises `VersionConflictError` carrying `current`; an unknown code raises `JobSpokeError` with the envelope
- [x] 2.8 Scenario tests for the modified requirements in `self-correcting-errors`, `entity-crud`, `validation-service` (`invalid_argument` with `allowed` for `format`; `invalid_filter` findings for `where`; `bad_order`; `unknown_section` with `allowed`; `id_required`; `server_owned_key`; `attachment_name_collision`; `child_type_not_permitted` with `permitted`; `cardinality_exceeded` with `scope`). Verify: 2.1–2.8 fail before section 3

## 3. Error classes and raise sites

- [x] 3.1 `core/typed_errors.py`: `A2KayError(abstract=True)`; one class per catalogue code with `code`, `kind`, `retryable`; delete the catch-all `ValidationError`. Verify: 2.1 passes
- [x] 3.2 Rewrite every `details={"reason": ...}` raise site and every reason-less `ValidationError`/`NotFoundError` raise per the design's mapping table. Verify: `rg '"reason":|reason=' src/` only hits result rows (graph/retrieval broken refs, job return dicts)
- [x] 3.3 `_validate_or_raise` (file and memory stores) raises `validation_failed` with all blocking findings, or `link_target_kind`. Verify: 2.6 passes
- [x] 3.4 `services/files`: entity reads for verbs turn `FrontmatterError` into `EntityUnreadableError`; report walks keep the `frontmatter_parse` finding. Verify: 2.5 passes

## 4. Version conflict

- [x] 4.1 `core/version.py`: delete `conflict_path` and the sibling write; `write_with_precondition` and `check_precondition` raise with `current`; drop `who`/`when_iso`. The store builds `current` in the read model. Memory store matches. Verify: 2.4 passes and `rg 'conflict_path|\.conflict\.' src/` is empty
  - Main had already deleted the sibling write (`update-merges-items`); the one remaining hit is `core/layout.py`'s generated `.gitignore` line `*.conflict.*.md`, kept on purpose so conflict files already in a vault stay out of git (D5).
- [x] 4.2 Update `services/entity_store.py` and `core/version.py` docstrings that describe the conflict sibling

## 5. Boundaries

- [x] 5.1 `mcp/server._error_wrap`: untyped exceptions → logged with a trace id → `internal_error` envelope; `content` = `message`. Verify: 2.2 passes
- [x] 5.2 `services/jobs/spoke_client`: rehydrate the envelope into the catalogue class via `a2effect.codes`; unknown code → `JobSpokeError` with the envelope. Verify: 2.7 passes
- [x] 5.3 CLI and HTTP renderers print/return the v2 envelope; exit codes unchanged. Verify: existing CLI exit-code tests pass

## 6. Close

- [ ] 6.1 Grep the vault's prompt, skill and constitution text (read-only) for `details.reason`, `conflict_path`, error class names; list what the owner must update before `mcp-wire-v2`
  - Not done here: this run was told not to touch the real vault. Left for the owner (or an agent allowed to read it) before `mcp-wire-v2`.
- [ ] 6.2 At archive, rewrite the `optimistic-concurrency` Purpose (it still promises a conflict file)
- [x] 6.3 `docs/glossary.md` gains "error code" and "error catalogue"; `docs/design/primitive-shelf.md` notes the `a2effect` promotion
- [ ] 6.4 `make check` green across the whole codebase
