## Context

ADR 0036 set the model; `render-entities-as-files` moved the file layout into
`a2kay.services.files`. What is left is the model itself and the interface between the
two storages. See proposal.md for why.

Current state (commit 7add8c4; amended at f1a1e2a — see "Since 7add8c4" below):

- `core/entity.py:67-76` — `Entity` is `type · id · uri · path · version · frontmatter ·
  body`. `frontmatter` is an open mapping annotated to pass ruamel's `CommentedMap`
  through pydantic untouched (`:55`), so comments survive a round trip through the model.
  `title` is a property over `frontmatter["title"]` (`:78-82`). No `parent`.
  `from_document`/`to_document` (`:89-105`) tie the model to `core.document.Document`.
- `services/entity_store.py:108-118` — `create(type_, *, id_, slug, parent: str, set,
  body, args)`. `MoveOutcome` (`:70-76`) returns `old_path`, `moved`, `removed` as paths.
  `move(ref, *, new_parent: str)` (`:131`).
- Server-owned keys are written by the file storage into the same mapping as fields:
  `type`, `id` in `services/files/compose.py:84-92`; `created`, `updated` at `:111-112`
  and on save in `services/files/store.py:187-191`; `attachments` at `store.py:303-306`;
  `projection_status` at `store.py:379-395`. `save(set=...)` accepts any of them.
- `services/entity_store_memory.py:52-58` holds a `Document` plus a `path`; `:302-309`
  fills `{n}` with the id for the path it reports.
- `services/enrichers/__init__.py` — two enrichers re-read `attachments` (`:84-87`) and
  `projection_status`/`projection` (`:105-116`) from the frontmatter the store already
  parsed. `routers/entity.py:126` runs them; `:131-133` puts `path` and `frontmatter` on
  the wire.
- `wire/models.py:110-124` — `EntityRead{uri, type, id, path, frontmatter, body,
  version, backlinks, outgoing, meta: dict}`. This change does not touch it.
- Readers of `entity.frontmatter` outside the file storage: `graph_indexer.py:199-282`
  (title, `projection_status`, identity keys, props, declared id/type),
  `validation.py:637,714`, `evidence_verification_service.py:96` (`attachments`; deleted since),
  `migration/provenance.py:49-51`, `search/index.py`.
- Store callers: `routers/entity.py` (all verbs), `routers/admin.py:350-369`
  (`profile_set` creates/saves the kernel with `set=`), `services/link_names.py:54`,
  `evidence_verification_service.py:93`.
- Jobs call verbs through `jobsdk/ctx.py` and get wire models back
  (`_RESPONSE_MODELS`, `:161-168`). `bootstrap/jobs/project_attachment.py:78` reads
  `entity.frontmatter["projection_status"]` and `:84` builds `vault_root / entity.path`;
  `extract_shared_sources.py:82` passes `frontmatter=to_frontmatter(entry)`.
- Explicit `{n}` via `args={"n": ...}` is used only by tests
  (`tests/routers/test_composition_*`, `tests/services/files/test_position.py:57`).
- Only one test file drives `MemoryEntityStore`; 109 test files mention `frontmatter`.

Since 7add8c4 (40 commits; the amendments below are folded into D2, D4, D9, D10 and the
tasks):

- `services/evidence_verification_service.py` is deleted (job-reads … evidence-matching-job).
  Its replacement, `bootstrap/jobs/match_evidence.py`, reads wire `frontmatter` ten times;
  `services/asks.py` and `bootstrap/jobs/adopt_inbox.py` are new wire readers too.
- `core.schema.SERVER_OWNED_KEYS` exists (strict-kind-fields): eight keys, `parent`
  included, exempted from `undeclared_field` "until they move under meta" — which is this
  change.
- `services/entity_store.py` `conflict_current` (update-merges-items) builds
  `details.current.frontmatter` from `entity.frontmatter`; it is wire content.
- 361 kay-vault files carry a `parent:` key (the `scoping_doc` template writes one); every
  one repeats what the placement says.
- The `if_version` keyword survives on the store protocol; the wire argument is `version`.

## Goals / Non-Goals

**Goals**
- The domain entity is `type · id · parent · fields · body · meta`, with a typed `meta`.
- One producer for every server-owned fact: the store.
- A store protocol with no path, slug or placeholder in it.
- A memory store that is a second storage, not a copy of the first one's file shape.
- The wire, the vault layout and the vault's files unchanged.

**Non-Goals**
- Any wire change (`mcp-wire-v2`), links as values (`links-as-values`), the error envelope
  (`error-catalogue`).
- Moving `core/frontmatter_io.py`, `core/document.py` or `core/file_pattern.py` out of
  `core`. The full "only `services.files` imports them" contract (decision D-W6 (3)) is
  not enforceable yet — see D11.
- Migrating the vault. Files are read and written in their current form.

## Decisions

### D1 — The entity model

```
Entity(frozen)
  type: str
  id: str
  parent: EntityURI | None       # where it is placed; None for a top-level entity
  fields: dict[str, Any]         # author data, title included; never validated on read
  body: str
  meta: Meta | None = None       # None only before the entity is written

Meta(frozen)
  uri: EntityURI
  version: str
  created: datetime | None       # None when the file carries no readable timestamp
  updated: datetime | None
  attachments: list[AttachmentEntry] = []
  projection: Projection | None = None

Projection(frozen)
  status: Literal["pending", "done", "failed"]
  engine: str | None; fidelity: str | None; reason: str | None
  lost: list[str] = []; warnings: list[str] = []
```

`AttachmentEntry` is the entry the attachment rules record (`attachments-behind-a-blob-store`
D3: name, media_type, size, sha256, role). This change moves the type into the model; it
does not change its fields.

`title` stays a property, now over `fields["title"]`: the title is a field (23 kinds
declare it), and a model attribute would be a second copy.

`fields` is a plain `dict[str, Any]`. The pass-through validator on `Frontmatter` goes:
comments no longer have to survive a trip through the model, because they never enter it
(D5). `Entity.ref` stays. `meta.uri` always equals `ref`; it is on `meta` because the owner
asked for `uri` on meta, and `mcp-wire-v2` reads it from there.

`from_document`/`to_document` are deleted; the file storage's parse/render replace them.

Reads stay total, as the `core/entity.py` docstring demands: fields are not coerced, and a
`created` that does not parse becomes `None` in meta while the raw value stays in the file
(the file store only patches keys a write names).

### D2 — Server-owned keys

One frozenset names the keys the file storage lifts out of frontmatter:
`type, id, parent, created, updated, attachments, projection_status, projection`. Parse moves
them into the entity's top level or `meta`; render writes them back. Both stores refuse a
`fields`/`set`/`unset` naming one of them with `ValidationError(reason="server_owned_key")`
— a domain invariant, so the memory store enforces it too, from a constant in the model
module (`core.entity.SERVER_OWNED`), which the file storage imports.

There is one constant, `core.entity.SERVER_OWNED`; `core.schema.SERVER_OWNED_KEYS` is
deleted and `validation` imports the new one. Once fields stop carrying these keys the
`undeclared_field` exemption covers nothing a reader sees, and goes too.

`parent:` in a file is a copy of the placement (361 kay-vault files, the `scoping_doc`
template). Parse lifts and discards it — the entity's `parent` comes from placement (D4) —
and the file store drops it from the document on every write, so it leaves each file the
next time that file is written. The template stops writing it. The kay-vault cleanup that
removes the rest in one write is a separate task (10.2), not a reader that accepts both.

**Amended in implementation.** Five kernel kinds (`source`, `project`, `research`,
`person`, `note`) declared an optional `id` field. With `id` server-owned no write could
fill it, so the declarations are removed, and the meta-schema now refuses a field named
for a server-owned key on any kind that is not an inline item kind (an inline item's `id`
is the item's own). `Entity` forbids unknown keywords, so a caller still passing
`frontmatter=` fails instead of building an entity with no fields.

### D3 — Who stamps `created`/`updated`

The store, always. The composer stops stamping; the store sets `meta.created`/`updated`
and the file storage renders them.

- create: `updated = now`; `created = created` argument or `now`.
- save: `updated = now` only when the patch changes something (the existing no-op probe,
  `store.py:194-201`, stays ahead of the stamp).
- Out-of-band edit: the watcher's reconcile pass already finds entities whose content
  hash differs from the index (`services/watcher.py`, `services/reconciler.py`). For each
  one, it calls the file store's `stamp_external_edit(ref, at)`, which read-patch-writes
  `updated = at` (and `created = at` when missing) and refreshes the indexes in the same
  write scope. The refreshed index already holds the stamped hash, so the watcher's echo
  of that write shows no divergence and nothing loops. `at` is the batch's observation
  time, not file mtime (a `git pull` sets mtimes to checkout time anyway).
  With `server-owned-history`, the stamp runs inside the watcher batch's write scope, so
  the "external edit" commit includes it.
- `stamp_external_edit` is on `VaultEntityStore` only: a memory store has no out-of-band
  writers.
- **Amended in implementation:** in a vault under history only the paths git reports
  dirty are stamped. A file a `git pull` brought in also diverges from the index until
  the sync re-indexes it; stamping it would turn someone else's edit into a local one and
  a commit nobody made. A vault with no history has no pull, so every divergence is
  stamped there.

Rejected: deriving `updated` from mtime or git on read. A read would then depend on the
filesystem clock or on history, and `version` would move without a write.

### D4 — `parent` on the entity

The file storage derives `parent` on parse: for a pattern with `{parent_path}`, the
container is the file in that folder that identifies as a container kind — read from disk,
never from the graph, so a parse depends on files only.

The indexer keeps its own post-walk `contained_in` binding (`_bind_containment`). Building
the edge from `entity.parent` at extraction would reintroduce the bug that binding fixes: a
child indexed before its container exists is skipped by the content-hash check from then
on, so an edge set at its one extraction stays unbound forever. A test pins that both
answers agree on the fixture vault and after a container is created after its child.

Above the store, `parent` is an `EntityURI`. The router resolves the wire's `parent`
string (`"136"`, `"project/136"`) through `graph.resolve` — it already does this in
`_check_composition_or_raise` — and passes the address. The file storage renders
`parent_path` from the parent entity's location. The memory store keeps the address.

### D5 — Comment preservation stays inside the file store

`save` in the file store stays read-patch-write over the `Document` it reads: it applies
`set`/`unset` to the parsed map, sets stamped meta keys, and writes, so comments, key order
and unknown keys survive (`store.py:183-218` today). The model never carries the map. The
composer keeps composing into the template `Document`, so template comments still reach
new files. `core.version.compute_version` gains an entry point over `(mapping, body)` so
the memory store can compute a version without a `Document`.

### D6 — The store protocol

```
get(ref) -> Entity
exists(ref) -> bool
create(type, *, id=None, parent: EntityURI | None = None, fields: Mapping = {},
       body: str | None = None, created: datetime | None = None) -> CreateOutcome
save(ref, *, set: Mapping = {}, unset: Sequence[str] = (), body: str | None = None,
     if_version=None, force=False) -> SaveOutcome
set_projection(ref, projection: Projection) -> SaveOutcome
move(ref, *, parent: EntityURI | None, if_version=None, force=False) -> MoveOutcome
remove(ref, *, if_version=None, force=False) -> None
write_overlay(ref, *, suffix: str, fields: Mapping = {}, body: str = "") -> OverlayOutcome
attach(...) -> AttachmentEntry;  read_attachment(...);  describe_attachment(...)
locate(ref) -> str            # transitional: the wire's `path`, and `admin locate` later
write() -> AbstractAsyncContextManager[None]

CreateOutcome(entity: Entity, companions: list[Entity])
SaveOutcome(entity: Entity, changed: bool)
MoveOutcome(entity: Entity)
OverlayOutcome(version: str, location: str)   # location: transitional, as locate
```

- `slug` and `args` are gone. `created` is the one extra argument beyond the owner's
  signature: migration provenance (entity-crud "Create respects an incoming created")
  needs a way in that is not a field.
- Touched paths leave the outcomes. The file store already reports every path it writes,
  moves or removes to the write scope's collector (`WriteScope.touched(...)`,
  `server-owned-history` D1/D4), which is what staging reads; it hands `IndexSet.apply` its
  lists itself. The router gets locations for the wire from `locate`, before and after a move.
- `set_projection` is separate from `save` because projection is meta; the router calls
  both inside one `write()` for the projection job's update, so it is one write scope and
  one commit.
- `locate` is the only path on the protocol, named transitional in its docstring; the
  memory store returns its would-be location.
- `record_attachments(ref, entries)` replaces the manifest. `admin verify_attachments
  --backfill` wrote hashes through `save(set={"attachments": …})`, which a server-owned
  key now refuses; this is that write, named.
- A stale write raises `VersionConflictError` with the current `Entity` on `.current`;
  the router turns it into `details.current` with the read's mapping (D9). The store
  knows no wire shape.
- `create` refuses an id that a file already holds under any name: with the name
  rendered from the title, an unindexed file with the same `{id}` and another title sits
  at a different path, so the path check alone no longer catches it.

### D7 — The name renders from the entity

The file storage fills `{slug}`:

- pattern with `{id}` or `{n}`: `slugify(fields["title"])` at create, else the id;
- slug-named pattern: the id. True today whenever only a slug is passed
  (`resolved_id = minted or slug`, `store.py:134`); not when both are, which D9 item 6
  lists.

A slug-named create with no id takes `slugify(title)` as the id; with no title either it
fails `id_required`. `{yyyy}`/`{mm}` still derive from the id. A move keeps the captured
name; a title change never renames.

All current callers keep their file names: `extract_shared_sources` passes
`slug=slugify(title)` (`bibliography.py:100`); `adopt_inbox` names `dropped_file` by a
digest slug with no id, which the router maps to the id; kernel/K kinds with `{id}` get
the title's slug, which is what agents pass today in practice. An agent passing a `slug`
unlike its title to a numbered kind gets the title's slug instead — see D9.

Explicit `{n}` is dropped with `args`: only tests used it.

### D8 — Enrichers removed; parse builds meta

`services/enrichers/` is deleted, with `EntityRouter(enrichers=...)` and the app wiring
(`app.py`, `routers/_base.py`). The file storage's parse builds `meta.attachments` from the
file's `attachments` list and `meta.projection` from `projection_status` + `projection`.
The router maps `meta` onto the wire envelope with the exact shapes the enrichers produced
(`{count, has_raw, names}`, `{status, engine?, fidelity?}`), omitting each when absent.

Rejected: keeping enrichers as a projection over typed meta. A pipeline whose only
producers are the store's own fields is a pass-through; it existed for a plug-in point
nobody plugs into.

### D9 — The router maps fields ↔ frontmatter until `mcp-wire-v2`

One module-private pair in `routers/entity.py`:

- in (create/update): split the wire `frontmatter` into `fields`, a `created` seed
  (create only), projection state (routed to `set_projection`), dropped keys
  (`type`, `id`, `updated`; `created` on update) and refused keys (`attachments` →
  `server_owned_key`). Wire `slug` → `id` when `id` is absent; wire `parent`/`args.parent`
  → resolved address; any other `args` key → `args_unexpected_keys` (the existing
  reason).
- out (read): `frontmatter = {**fields, type, created, updated, attachments?,
  projection_status?, projection?}`; `path = locate(ref)`; `version = meta.version`.

The same `out` mapping builds `version_conflict`'s `details.current.frontmatter`
(`conflict_current`), so a refusal and a read show one shape.

Wire content that differs from today, all visible to a client that inspects it:
1. `frontmatter` key order: fields first, server-owned keys after.
2. `frontmatter` has no `id` key (the id is `EntityRead.id`); today slug-named kinds show
   one.
3. An unparseable `created`/`updated` is absent from `frontmatter`; today it is echoed.
4. A `slug` unlike the title no longer names a numbered kind's file (D7); `args={"n": …}`
   is refused.
5. An empty `attachments: []` in a file no longer produces `meta.attachments` with count 0.
6. A slug-named kind created with both an `id` and a different `slug` is named by its id
   (`Projects/15/…` under the kernel pack); before, the slug named the file and the id
   sat in frontmatter. For such a kind the id is the name.

Rejected: rename on the wire only, over a storage-shaped core. The consumer contract would
then be a mapping over `frontmatter` in every verb, `mcp-wire-v2` would have to change the
core anyway, and the memory store would stay a copy of the file shape.

### D10 — Jobs

Jobs see wire models through `ctx`, which does not change. What changes:

- `project_attachment`: the pending guard reads `entity.meta["projection"]["status"]`
  instead of `frontmatter["projection_status"]`. Its `ctx.update(frontmatter={
  "projection_status": ..., "projection": {...}})` keeps working through D9's mapping. It
  still locates bytes by `vault_root / entity.path` and the source role from
  `frontmatter["attachments"]`; both move when `mcp-wire-v2` removes `path` and the blob
  store offers a local-file handle.
- `extract_shared_sources`: `bibliography.to_frontmatter`/`SourceFrontmatter` become
  `to_fields`/`SourceFields`; the call is otherwise unchanged.
- `adopt_inbox`: passes its digest slug as `id_` rather than `slug`.
- `match_evidence`, `adopt_inbox` and `services/asks.py` create asks with a `slug` unlike
  the title; under D7 an ask's file name becomes the slug of its question, cut at 48
  characters. They stop passing `slug`. Their wire reads of `frontmatter` keep working
  through D9 (none reads `id`, `created` or `updated` out of it — checked before group 4).

### D11 — Import contract

A new `forbidden` contract: `a2kay.core.entity`, `a2kay.services.entity_store`,
`a2kay.services.entity_store_memory`, `a2kay.routers`, `a2kay.jobsdk`,
`a2kay.bootstrap.jobs` may not import `a2kay.core.document`, `a2kay.core.frontmatter_io`
or `a2kay.core.file_pattern`. `routers/meta.py:172` builds a `Document` for the context
overlay; `files.documents.write_document` takes `(fields, body)` instead.

Not in this contract, deliberately: `services.feedback_store` and `services.validation`
(declared PERMANENT importers of `frontmatter_io` in `pyproject.toml` — not entities, and
the gate needs the parse error), `core.version` (hashes a document), and
`core.schema`/`meta_schema`/`vault_placement` (read `file_pattern`). D-W6 (3) as worded
("only `services.files` imports them") would break on all of these; `mcp-wire-v2` has to
word it with that allowlist.

## Risks / Trade-offs

- [Big internal diff: every `.frontmatter` reader and 100+ test files] → Tasks go model
  first with a temporary `Entity.frontmatter` compatibility property that assembles
  `{**fields, server-owned}`; readers move one module per step; the property is deleted in
  the last step, and its deletion is what proves nothing reads it. `make check` green at
  every step.
- [Migration writer] → it drives verbs over the wire (`cli/migration_writer.py:130-181`),
  so it keeps working through D9; its `created` seed is the case D3/D6 `created=` exists
  for. A test pins that a migrated entity keeps its seeded `created`.
- [Out-of-band stamp loops or fights an editor] → the stamp refreshes the index before
  the echo arrives; a scenario pins "stamp does not re-trigger itself". An editor holding
  the file open sees one extra write per save batch, the same as any server write.
- [Ordering with `server-owned-history`] → history lands first and already stages from the
  write scope's collector (`WriteScope.touched(...)`), never from outcomes; removing paths
  from outcomes here changes nothing about what is committed. Task 3.3 keeps every
  `touched(...)` call when the outcomes lose their paths.
- [`parent` derived in two places during the transition] → the indexer switches to
  `entity.parent` in the same step that parse sets it, with a test that the indexer's
  `contained_in` target equals `entity.parent` for every fixture entity.
- [Wire content drift, D9 list] → each item has a router test; the owner sees the list
  before apply.

## Migration Plan

No vault migration. Deploy is a normal release. Rollback is a revert: files are written in
the same layout and keys, so an older build reads them unchanged.

## How tests move

- Verb tests (create/update/delete/move, cardinality, composition, no-op, version
  conflict) move to `MemoryEntityStore` via `EntityRouter(store=...)`; they need no vault
  and no graph for the store half. Tests needing backlinks or containment keep a real
  vault.
- Tests that are about the file — comment preservation, key order, `{n}` positions, name
  rendering, template comments, out-of-band stamp — stay on `VaultEntityStore` under
  `tests/services/files/`.
- One contract test runs the same create/read/save/move/remove sequence against both
  adapters and asserts equal `Entity` values (ignoring `meta.version`, which hashes
  different canonical forms) — the "two backends return the same types" rule in AGENTS.md
  §2.
- Router mapping tests pin D9 both ways, including the five content differences.
- `tests/services/test_enrichers.py` is deleted; its cases move to parse tests
  (`meta.attachments`, `meta.projection`) and router envelope tests.
