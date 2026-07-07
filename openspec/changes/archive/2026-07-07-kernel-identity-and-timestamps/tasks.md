## 1. Write-path timestamps (entity-crud)

- [x] 1.1 In `entity.create`, stamp `updated = now_iso()` and `created = incoming.created or now_iso()` onto the frontmatter before write (respect a migration-seeded `created`).
- [x] 1.2 In `entity.update`, set `updated = now_iso()` and leave `created` untouched (merge path in `_entity_helpers`/`entity.py`).
- [x] 1.3 Tests: create stamps both; create respects incoming `created`; update bumps `updated` but preserves `created`; a migration-writer skip (unchanged `source_hash`) does not bump `updated`.

## 2. Ontology field declarations (ontology-packs)

- [x] 2.1 Add optional `aliases` (list[string]) + `legal_name` (string) fields to every kernel ontology yml (`note`, `person`, `project`, `research`, `adr`, `artifact`, `timeline`).
- [x] 2.2 Add optional `aliases` + `legal_name` to the k-pack `company` and `person` overrides; add `website` + `country` to `company` and `website` to `person`.
- [x] 2.3 Tests: kernel + k kinds declare the identity fields; a company with only id/title/tags validates clean; a company/person with website/country/legal_name/aliases validates clean.

## 3. Index aliases + legal_name (graph-index)

- [x] 3.1 Add a generic `node_key(node_uri, key)` resolution-key index (holds each alias + legal_name as keys; no per-field column — avoids hardcoding fields into the graph schema).
- [x] 3.2 In `graph_indexer`, load `legal_name` + each `aliases` entry from frontmatter and fold them into `node_key` during indexing.
- [x] 3.3 Tests: an entity with aliases + legal_name indexes them; an entity without indexes cleanly (no aliases, empty legal_name) and still resolves by id/title.

## 4. Resolve on the new keys (id-links)

- [x] 4.1 Widen `graph_store.resolve()` to match `id | title | legal_name | alias`, preserving the exactly-one-match rule (>1 → pending, never auto-bound).
- [x] 4.2 Tests: alias resolves; legal_name resolves; an alias shared by two nodes stays pending; existing id/title resolution + ambiguous-id-pending scenarios still pass.

## 5. Gate

- [x] 5.1 `make check` green (ruff + ty + a2lint + pytest, whole codebase, no carve-outs).
