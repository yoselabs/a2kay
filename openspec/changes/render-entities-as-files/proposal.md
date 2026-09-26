## Why

The question "which entity is this file?" is answered in five places, and they disagree.

- `graph_indexer._id_for` + `file_pattern.identify_type` is the rule ADR 0032 wrote down.
  `search/index.py` reaches it by importing three private names.
- `sync._node_from_pattern` picks the first type in dict order, did not canonicalize until
  a2kay-wj2, and spells a missing uri `""`.
- `reconciler._identify` runs its own `rglob` walk and a bare placement match.
- `entity_reader`, `ontology_store.declared_path` and `entity_store_memory` build paths
  back from an id by filling `{"id": x, "n": x, "slug": x}`.
- A uri is built five ways across 13 modules; three skipped canonicalization.

Underneath, two values are stored twice. A kind whose name has an `{id}` slot carries the
id in the folder name **and** in frontmatter; the real vault has 11 disagreements in 283.
And `{n}` in a decision's file name is filled with the vault-wide id, while the vault
numbers decisions per project — 14 projects each have a `0001`.

ADR 0036 settles the model: how an entity is laid out as files is the file storage's
rendering, not domain data.

## What Changes

- **`EntityURI` canonicalizes and validates when constructed.** A padded numeric id or a
  malformed type cannot be held. `uri.build` is deleted; `uri.ref` stays as the one
  constructor that takes a non-string id.
- **New package `a2kay.services.files` — the file storage.** It owns both directions:
  - *parse*: a vault-relative path plus its frontmatter → the entity's identity
    (type, id, uri, parent path), and file → `Entity`.
  - *render*: an entity → its path, its `{n}`, and the frontmatter it writes.
  - the walk over indexable files.
  The vault `EntityStore`, placement, composition, attachments and the entity reader move
  into it.
- **Callers ask the file storage.** The indexer, search index, sync, reconciler,
  validation gate and migration provenance stop reading `file_pattern` and stop parsing
  frontmatter themselves.
- **The id is written once.** For a kind with an `{id}` slot, create no longer writes
  `id:` into frontmatter; the K pack drops its required `id` field for those kinds and
  pads counter-numbered names with `{id:03}` (`source` keeps `{id}`: its ids are hashes).
  A width reads as a minimum digit count.
- **`{n}` is a position in the parent's folder.** Minted as the highest `{n}` in the
  target folder plus one; a move takes the next number in the new folder; a `{n}` without
  `{parent_path}` is refused by the meta-schema; a duplicate `{n}` in one folder is a
  validation finding.
- **Import contract:** outside `core`, only `a2kay.services.files` imports
  `core.file_pattern`. The markdown-owner allowlist loses the walkers and gains
  `files.walk`.

Out of scope, filed separately: stripping `id:` from the existing vault and re-iding the
per-project decisions (a supervised migration, Alex present).

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `id-links`: a uri cannot hold a non-canonical id.
- `entity-crud`: the id is written once; `{n}` is a per-folder position; create's minting rule.
- `vault-layout`: the file storage is the one reader of a kind's layout.
- `ontology-engine`: the meta-schema refuses `{n}` without `{parent_path}`.
- `validation-service`: a duplicate `{n}` in one folder is a finding.

## Impact

- Code: `core/uri.py`, `core/file_pattern.py`, new `services/files/`, `services/graph_indexer.py`,
  `services/search/index.py`, `services/sync.py`, `services/reconciler.py`,
  `services/validation.py`, `services/migration/provenance.py`, `services/ontology_store.py`,
  `services/entity_*` (moved), K pack ontology.
- Wire: none. `WriteResult`, `EntityRead` and every verb keep their shapes.
- Vault: new numbered entities are written without `id:`; existing files are untouched.
