## Why

ADR 0036 says the domain entity is `type · id · parent · fields · body` and that how it
looks on disk is the file storage's business. The code stops halfway:

- `core/entity.py` `Entity` still carries `path` and `frontmatter`; `title` is
  `frontmatter["title"]`; there is no `parent`.
- The `EntityStore` protocol (`services/entity_store.py`) speaks `slug`, `args` and
  `MoveOutcome.old_path` — file names and pattern placeholders, in the interface both
  storages share.
- Server-owned values sit in the same open mapping as the author's fields: `type`, `id`,
  `created`, `updated` stamped in `services/files/compose.py`; `attachments` and
  `projection_status` written in `services/files/store.py`. Nothing stops a caller from
  overwriting them, and every reader has to know which keys are "really" data.
- The in-memory store keeps a `Document` and a `path`, so the second storage is a copy of
  the first one's file shape.
- `meta` on read is assembled by a separate enricher pipeline (`services/enrichers/`) that
  re-reads the frontmatter the store already parsed — two producers for one fact.

The consumer (an AI agent over MCP) is meant to see entities, fields, links and types.
That cannot be built on a core that is shaped like a file. This change fixes the core and
the store protocol first, with the wire held still, so `mcp-wire-v2` can later change the
wire over a core that already has the right shape.

## What Changes

- **The domain entity is `type · id · parent · fields · body · meta`.** `fields` is the
  author's data only (including `title`). `meta` is a typed model: `uri`, `version`,
  `created`, `updated`, `attachments[]`, `projection?`. `path` and `frontmatter` leave the
  domain model. `parent` is an address, set from the entity's placement.
- **Server-owned values are not fields.** `type`, `id`, `created`, `updated`,
  `attachments`, `projection_status` and `projection` cannot be written as fields; a store
  refuses them (`server_owned_key`).
- **The store stamps `created`/`updated`**, on its own writes and — new — on an
  out-of-band edit the watcher reports, so `updated` means "last changed", whoever changed
  it.
- **BREAKING (internal): `EntityStore` protocol.** `create(type, *, id=None, parent=None,
  fields, body, created=None)`; `slug` and `args` are gone. Outcomes return entities, not
  paths. `move(ref, *, parent)`. Projection state has its own write (`set_projection`).
  A transitional `locate(ref)` exists only so the unchanged wire can still report a path.
- **The name renders from the title.** For a kind whose file name has an `{id}` or `{n}`
  slot, `{slug}` is the slug of the title at create. For a slug-named kind the id is the
  name, as today; a create with no id mints it from the title.
- **Explicit `{n}` is no longer accepted.** A position is always minted by the file
  storage.
- **The memory store holds fields,** not documents. It stays the fast adapter for verb
  tests.
- **Read enrichers are removed.** `meta.attachments` and `meta.projection` are built by
  the file storage's parse, the one producer.
- **Wire unchanged.** `EntityRead`, `CreateResult`, `WriteResult`, `MoveResult` keep their
  shapes. The entity router maps `fields`+`meta` to `frontmatter` and back, and `locate`
  to `path`, until `mcp-wire-v2`.
- **Bundled jobs** stop reading server-owned values out of `frontmatter`.
- **Import contract:** the domain entity, the store protocol, the memory store, routers,
  `jobsdk` and bundled jobs may not import `core.document`, `core.frontmatter_io` or
  `core.file_pattern`.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `entity-crud`: the entity's shape; server-owned values; who stamps timestamps
  (including out-of-band edits); create by fields with no slug; the name from the title;
  no explicit `{n}`; the store returns entities, not paths.
- `read-enrichers`: the `meta` envelope is built from the entity's typed meta; the
  enricher pipeline and its two enrichers are removed.
- `attachment-projection`: projection state is part of the entity's meta, written by its
  own store operation, and surfaced on read without an enricher.
- `layer-contract`: the domain entity layer names no document, file I/O or file pattern.

## Impact

- Code: `core/entity.py`, `core/document.py` (no longer imported by the model),
  `core/version.py` (a version over a mapping and a body), `services/entity_store.py`,
  `services/entity_store_memory.py`, `services/files/` (new `parse`/`render` split, store,
  compose, walk), `services/enrichers/` (deleted), `routers/entity.py`, `routers/admin.py`
  (`profile_set`), `routers/meta.py` (context overlay), `services/validation.py`,
  `services/graph_indexer.py`, `services/evidence_verification_service.py`,
  `services/reconciler.py` + `services/watcher.py` (out-of-band stamp),
  `bootstrap/jobs/project_attachment.py`, `bootstrap/jobs/extract_shared_sources.py`,
  `services/bibliography.py`, `pyproject.toml` (import contract).
- Wire: shapes unchanged. Three content differences, listed in design.md D9.
- Vault: no migration. Files are read and written in the same layout; `updated` now also
  moves on hand edits.
- Tests: most verb tests move to the memory store; comment-preservation and layout tests
  stay on the file storage.
- Depends on `server-owned-history` (write scope collects touched paths) and
  `attachments-behind-a-blob-store` (attachment entry shape); precedes `links-as-values`
  and `mcp-wire-v2`.

## Order

Depends on `attachments-behind-a-blob-store` (then the vault migration, bead a2kay-e2l); followed by `links-as-values`. Binding implement/archive order: 1 `server-owned-history` → 2 `attachments-behind-a-blob-store` → vault migration → 3 `entity-is-fields-and-meta` → 4 `links-as-values` → 5 `error-catalogue` → 6 `mcp-wire-v2`.
