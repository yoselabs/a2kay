Every step ends with `make check` green. Tests first in each group.

## 1. The model, alongside the old shape

- [x] 1.1 Tests: `Entity` has `type, id, parent, fields, body, meta`; `title` reads `fields["title"]`; `Meta`/`Projection` round-trip; an unparseable `created` becomes `None`; `SERVER_OWNED` names the eight keys (`parent` included) — `tests/core/test_entity.py` fails first
- [x] 1.2 `core/entity.py`: add `parent`, `fields`, `meta`, `Meta`, `Projection`, `AttachmentEntry` (moved from `services/files/attachments.py`), `SERVER_OWNED`; keep `path`/`uri`/`version`/`frontmatter` as temporary compatibility properties derived from the new attributes; `core.schema.SERVER_OWNED_KEYS` deleted, `validation` imports `SERVER_OWNED`; `make check` green
- [x] 1.3 `core/version.py`: version over `(mapping, body)`; test that it equals the `Document` version for the same content

## 2. The file storage parses and renders the model

- [x] 2.1 Tests (`tests/services/files/test_parse.py`): a file with `type, id, created, updated, attachments, projection_status, projection, title, status` parses to fields `{title, status}` plus meta; a decision under project `85` parses with `parent = kay://entity/project/85`; a top-level entity has none; a stale `parent:` key is lifted and discarded
- [x] 2.2 `files.parse` (file → `Entity`) and `files.render` (entity + base document → document), used by `walk.read_entity` and `store._entity`
- [x] 2.3 Tests: `{slug}` renders from the title for `{id}`/`{n}` kinds, from the id for slug-named kinds; retitle does not rename; slug-named create with only a title mints the id; with nothing, `id_required`
- [x] 2.4 Placement renders `{slug}` per D7; `compose` stops stamping `created`/`updated` and stops writing `type`/`id` (render does); the `scoping_doc` templates (k pack and kernel, if any) stop writing `parent:`

## 3. The protocol and both stores

- [x] 3.1 Tests: a store write naming a server-owned key fails `server_owned_key` (both adapters); `set_projection` writes projection meta; `locate` returns the location; `CreateOutcome.companions` are entities; `MoveOutcome` carries only the entity
- [x] 3.2 `services/entity_store.py`: new signatures (D6); outcomes without paths
- [x] 3.3 `VaultEntityStore`: new signatures; `set_projection`; `locate`; `created=` seed; stamps `updated` only on a real change; touched paths keep going to the write scope's collector (`WriteScope.touched(...)`, which staging reads) and to `IndexSet.apply`, not the outcome; `_mark_pending_if_projecting` goes through `set_projection`
- [x] 3.4 Test: setting one field keeps a comment on another and an unparseable `created` in the file, and drops a stale `parent:` key (file store only)
- [x] 3.5 `MemoryEntityStore` holds fields, body, parent and meta; templates are `(fields, body)`; no `Document`, no `{n} = id`
- [x] 3.6 Contract test: the same create/read/save/set_projection/move/remove sequence against both adapters returns equal entities (ignoring `meta.version`)

## 4. The router keeps the wire still

- [x] 4.1 Tests (`tests/routers/test_entity_wire_mapping.py`): wire `frontmatter` in → fields, `created` seed, projection routed, `type`/`id`/`updated` dropped, `attachments` refused; `slug` → id for slug-named kinds; `args` other than `parent` refused; read out → frontmatter, `path` from `locate`, meta envelope shapes; `version_conflict` `details.current` uses the same mapping; `parent` on update refused; the five D9 differences pinned
- [x] 4.2 `routers/entity.py`: the mapping; parent resolved to an address before the store call; `path`, `old_path`, `new_path`, `emitted` from `locate`
- [x] 4.3 `routers/admin.py` `profile_set` uses `fields=`; `routers/meta.py` context overlay writes `(fields, body)` through `files.documents`
- [x] 4.4 Existing verb tests pass unchanged except those using `args={"n": …}` (moved to assert refusal) and slug-unlike-title cases (updated to D7)

## 5. Enrichers out

- [x] 5.1 Tests: read envelope from typed meta — `{}` with nothing, `attachments` `{count, has_raw, names}`, `projection` `{status, engine?, fidelity?}`, and the store/envelope agreement scenario
- [x] 5.2 Delete `services/enrichers/`, the router's `enrichers=` parameter, the app wiring, and `tests/services/test_enrichers.py`

## 6. Readers move off `frontmatter`

- [x] 6.1 `validation.validate_entity` reads `entity.fields`; the gate parses through `files.parse`; validation tests green
- [x] 6.2 `graph_indexer`: title and identity keys from fields; `projection_status` column from `meta.projection`; props from fields plus `created`/`updated`; declared id/type from the file storage's parse facts; `contained_in` keeps its post-walk binding (D4), with a test that it equals `entity.parent` on the fixture vault and when a container is created after its child
- [x] 6.3 `search/index.py`, `migration/provenance.py`, `link_names.py`, `discovery.py`, `services/asks.py`, `feedback_store.py`, `files/verify.py` off `frontmatter`
- [x] 6.4 Delete the compatibility properties on `Entity` (`path`, `uri`, `version`, `frontmatter`); `make check` green proves nothing reads them

## 7. Out-of-band edits

- [x] 7.1 Tests (`tests/services/test_watcher_stamp.py`, real vault): a hand edit moves `updated` to the observed time and keeps `created`; a file with no `created` gets one; the stamp's echo stamps nothing and publishes no event
- [x] 7.2 `VaultEntityStore.stamp_external_edit(ref, at)`; reconcile calls it for each diverged entity inside the watcher batch's write scope

## 8. Jobs

- [x] 8.1 `project_attachment` reads status from `meta["projection"]`; its test covers pending, done, and failed through the mapping
- [x] 8.2 `bibliography.to_fields`/`SourceFields`; `extract_shared_sources` uses them; `adopt_inbox` passes its digest as `id_`; both job tests green over the loopback ctx (`tests/services/jobs/test_loopback_ctx.py`)
- [x] 8.3 `match_evidence`, `adopt_inbox` and `services/asks.py` create asks without a `slug`; ask file-name assertions in `tests/test_asks.py` and `tests/services/jobs/test_match_evidence.py` follow D7

## 9. Contract and docs

- [x] 9.1 `pyproject.toml`: the D11 forbidden contract; a layer-contract test that every named module exists; `lint-imports` green
- [x] 9.2 Glossary: entity, fields, meta, server-owned key; `core/entity.py`, `services/entity_store.py` and `entity_store_memory.py` docstrings describe the new model
- [x] 9.3 `openspec validate entity-is-fields-and-meta --strict`; `make check`

## 10. Kay-vault

- [x] 10.1 Refresh kay-vault's pack copies (templates without `parent:`)
- [x] 10.2 Remove `parent:` from the 361 kay-vault files in one write; doctor exits 0
