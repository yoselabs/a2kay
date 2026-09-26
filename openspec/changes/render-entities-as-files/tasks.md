## 1. An address that cannot be non-canonical

- [x] 1.1 Tests: `EntityURI("project", "085")` holds id `85`; a bad type or id raises `URIError`; a statement uri round-trips
- [x] 1.2 `EntityURI.__post_init__` validates and canonicalizes; `uri.build` deleted, its callers use `ref`
- [x] 1.3 `Entity.ref`, `retrieval.ref_to_uri`, `entity_reader`, `graph_indexer._entity_uri`, `graph_store._type_id_anchor_uri` stop canonicalizing by hand
- [x] 1.4 `entity_store_memory` attachment uri uses `attachment_uri`; the two `type/id` anchor parsers become `uri.parse_anchor` (`validation.py`'s report key for an unwritten entity is a label, not an address, and stays)

## 2. The package, no behaviour change

- [x] 2.1 `services/files/` created; `VaultEntityStore` (`store.py`), `entity_placement`, `entity_compose`, `entity_attachments` moved in; `entity_reader` folded into `placement`. The `EntityStore` Protocol stays at `services/entity_store.py` and `MemoryEntityStore` stays beside it: they are the interface and the other storage, not file storage
- [x] 2.2 Every importer updated; the old modules deleted; pyproject contracts updated to the new names

## 3. One identification rule

- [x] 3.1 Tests: `identify` over the cases `identify_type` and `_id_for` cover today, plus path-only
- [x] 3.2 `files.identity`: `FileIdentity`, `identify`; `file_pattern.identify_type` and `graph_indexer._id_for` / `_identify_type` / `_entity_uri` removed
- [x] 3.3 `files.walk`: `iter_indexable`, `read_entity`, `iter_entities`
- [x] 3.4 `graph_indexer` takes entities from the walk
- [x] 3.5 `search.index` takes entities from the walk; no private import from `graph_indexer`
- [x] 3.6 `reconciler` uses the walk (no `rglob`)
- [x] 3.7 `sync` identifies an unindexed dirty file with `read_entity`; `_node_from_pattern` deleted
- [x] 3.8 `validation` gate, `type_mismatches` and `move`'s declared-type rewrite use `type_of` (the type half of `identify`)
- [x] 3.9 `migration.provenance` uses the walk
- [x] 3.10 `ontology_store.declared_path` moves into the file storage

## 4. The id is written once

- [x] 4.1 Tests: creating a `{id}`-slot entity writes no `id:`; a slug-named entity still does; a template's `id:` line is dropped for `{id}`-slot kinds
- [x] 4.2 `compose` applies the rule
- [x] 4.3 K pack: `id` removed from `fields` for company, person, project, research, source; counter-numbered patterns `{id:03}` (`source` keeps `{id}`)
- [x] 4.4 A width reads as a minimum digit count; a word id for a padded kind is `placement_arg_invalid` on create, not found on read

## 5. `{n}` is a position in the parent's folder

- [x] 5.1 Tests: first decision in a project is `0001`; the next after a gap is highest + 1; a move takes the next number in the new folder; explicit `n` is honoured; the id is still vault-wide
- [x] 5.2 `build_args` stops setting `n = id`; placement mints `{n}` from the folder
- [x] 5.3 `move` re-mints `{n}` in the destination
- [x] 5.4 The path-from-id fallback is refused for `{n}` patterns
- [x] 5.5 Meta-schema: `ordinal_without_parent`
- [x] 5.6 `validate_vault`: `duplicate_position`

## 6. The contract

- [x] 6.1 import-linter: outside `core`, only `files.placement` imports `core.file_pattern`
- [x] 6.2 markdown-owner allowlist: walkers removed, `entity_*` lines become `services.files`
- [x] 6.3 Glossary: file storage, rendering, `{n}` position; VaultPlacement and EntityStore entries point at the new package
- [x] 6.4 `openspec validate render-entities-as-files --strict`; `make check`
