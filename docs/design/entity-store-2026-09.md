# Design record — repository over the file (C0 Design 1)

Status: agreed 2026-09-21. Rolling out as `a2kay-641`; change 1 is proposed at `openspec/changes/layer-contract/`.
Measured against `890542f`. Vocabulary per `CONTEXT.md`.

---

## The decision

**Design 1 — a repository over the file; the sidecars stay indexes.**

The vault's `.md` file remains the only complete copy of an entity. `graph.duckdb` is a
partial projection of frontmatter (five structural keys as columns, flat scalars as
`node_prop` rows, nested objects dropped, no body); `search.duckdb` is a lossy chunk
index. Neither can reconstruct an entity. Therefore reads split by cost, and the split
is made visible in the code rather than left to each call site.

Rejected: **Design 2** (duckdb becomes the store, markdown becomes an export/import
format). Coherent, but it makes an out-of-band edit a merge rather than a read, rewrites
the version/conflict machinery, and stops `philosophy.md §2` layer 0 being true in
practice. Not required for the stated goal, which is comprehensibility.

## The principle this change establishes

> **Each layer returns the abstraction built for its own consumers.**

Proposed for `AGENTS.md §2` as a code rule, because it decides most of the questions
below without re-deriving them. Corollary already in force: *"a projection to a
different contract for a different reader is not a codec"* — which is why
`routers/ontology._describe` stays hand-written.

## Path policy

`path` is a value the store **returns**. Nothing above the store constructs or passes
one. Addressing above the store is by `(type, id)` / `EntityURI` only.

Paths therefore survive in exactly two places, both of which need them by definition:
the disk adapter inside `EntityStore`, and the indexer's file walk.

Consistent with ADR 0032 — the folder path is still the identity; it is derived in one
place and carried as a URI thereafter. `path` stays on the wire (`EntityRead`,
`CreateResult`, `WriteResult`, `MoveResult`, `EntitySummary`) because the vault is a
folder a human opens.

---

## The two modules

### `Entity` — the domain value

Promoted from `services/validation.py:202`, **not newly invented**. The existing frozen
dataclass already carries `type`, `frontmatter`, `body`, `uri` and its docstring already
states the intent: *"a2kay's rows are markdown files, but the file is only one way to
obtain one… this is the unit — not a file, not a payload, and not three loose
arguments."* It has one consumer and lives in the wrong layer.

Moves to the domain layer. Becomes pydantic, frozen.

```python
class Entity(BaseModel):
    model_config = ConfigDict(frozen=True)

    type: str
    id: str = ""
    uri: str | None = None          # absent until written — a create validates before it has an address
    path: str | None = None         # returned, never supplied
    version: str | None = None
    frontmatter: Mapping[str, Any] = {}
    body: str = ""

    @property
    def title(self) -> str | None: ...   # reads frontmatter — NOT a second copy
    @property
    def ref(self) -> EntityRef: ...
```

**Two strata, and only one is typed.** `type`/`id`/`uri`/`path`/`version` are strings
a2kay constructs itself, so no user value reaches a validator and nothing can raise on a
read. `frontmatter` stays an open, untyped mapping. This is what keeps reads total — the
constraint that exists because one job file with `timeout_seconds: "5m"` made every job
in its directory undiscoverable (`core/schema/coerce.py:9-11`).

**`title` is a property, not a field.** Hoisting it would put the same value in two
places and violate one-notion-per-value. The `node` table does mirror frontmatter keys as
columns, deliberately, with a documented skip-list so the indexer cannot double-project
them (`graph_store_schema.py:23-39`) — that is a query-path decision and does not
transfer here.

**`body` is the entity's one unstructured-content field**, not "the markdown half".
`EntityType.body` already holds a *policy* (`optional | expected | none | derived`), so
the type system already treats the body as a declared slot. Verified: no ontology in
either bundled pack declares a frontmatter field named `body`.

### `EntityStore` — document reads and every write

Owns every `Path` operation and all bytes under an entity's directory.

```python
class EntityStore(Protocol):
    def get(self, ref: EntityRef) -> Entity                # opens the document
    def exists(self, ref: EntityRef) -> bool

    def create(self, type_: str, *, set: Mapping[str, Any] = {},
               body: str | None = None, id_: str | None = None) -> Entity
    def save(self, ref: EntityRef, *, set: Mapping[str, Any] = {},
             unset: Sequence[str] = (), body: str | None = None,
             if_version: str | None = None) -> SaveOutcome
    def move(self, ref: EntityRef, to: EntityRef) -> Entity
    def remove(self, ref: EntityRef) -> None

    def attach(self, ref, name, data, *, media_type, role) -> Attachment
    def read_attachment(self, ref, name) -> bytes

    def write(self) -> AbstractAsyncContextManager[None]   # one critical section
```

Absorbs: `fp.resolve` / `fp.reverse_match`, `rglob`, `shutil`, `mkdir`, `unlink`,
template loading from `.a2kay/templates/`, the version precondition and its conflict
sibling, atomic write, and the container-vs-leaf relocation rule.

Two adapters: disk (production) and in-memory (tests). The second is what unblocks the
143 of 179 test files that build a real vault today because there is no other way in.

**Writes are key-level patches.** `set` / `unset` / `body`. Most writes change one or two
keys; the store reads, merges key by key, and writes. This is what lets the three writes
of a single `create` — compose, attachment/pending mark, companions — collapse into one
inside a write scope. It also removes the trap `AGENTS.md` names: `with_frontmatter`
drops every author comment unless handed a *complete* mapping, and four call sites must
currently remember that. Under a patch interface no caller assembles frontmatter, so the
trap has nowhere to fire. The store assembles the complete payload `yaml_merge.merge_into`
requires; that assembly is its job and nobody else's.

**Writes are idempotent and say so.** `save` compares the merged content against current;
on a match it writes nothing, reindexes nothing and publishes no change event.
`SaveOutcome` carries `changed: bool`, and `WriteResult` gains the same field. This is the
recorded rule — *"a returned handle is part of the contract … a did-anything-change flag;
dropping one is a bug"* — and it is genuinely missing today (`WriteResult` is
`uri, path, version, warnings`). Additive wire change; `tests/mcp/test_mcp_surface_invariant.py`
updates deliberately.

**The write scope owns the lock.** `async with store.write():` replaces
`@serialized_write` on the verbs. The lock stays one process-wide non-reentrant
`asyncio.Lock`, and the whole read-check-write of an `if_version` precondition stays
inside it (`core/writes/write_guard.py:70-73`). Per-call locking is **ruled out**: a create would
become three separately-locked writes with another writer able to land between them.
`admin.sync` and the two `meta` write verbs move to the same scope.

### `Retrieval` — metadata reads, never a file

Backs `entity_list_` and the graph and search read verbs. Holds `GraphStore` and
`SearchStore`; the routers stop holding them. Cursor encoding and fuzzy suggestion move
out of the wire layer. The search verb's own `is_empty() → build()` decision moves behind
`IndexSet`, removing the third index-build entry point.

---

## Settled sub-decisions, with their reasons

| decision | reason |
|---|---|
| Two modules, not one | a single name over two storage backends is how `graph_store` reached a 35-method interface. Two also makes the layer contract expressible: services may hold `Retrieval`; only entity verbs may hold `EntityStore`. |
| Attachments inside `EntityStore` | their location is derived from the entity's own file shape (`README.md` → `{dir}/attachments/`, else `{stem}.attachments/`). Splitting them exports that rule back above the store. Revisit the split much later. |
| Entities + templates only | templates are read *during* create, so that read belongs inside. Ontology, feedback, inbox and config keep their existing owners. A store covering all markdown would be a file-I/O module re-wrapping `frontmatter_io`, and fails the deletion test. |
| `frontmatter_io` restricted to `EntityStore` + the indexer | enforced by the layer contract, not convention. If a router can still call it, the store is optional, and an optional store gets bypassed. The indexer's exemption is honest: walking files is its job. |
| `entity_list_` reimplemented, not deleted | `graph_query` is already a strict superset (it takes `type` plus `parent`/`backlinks_of`/`outgoing_of`/`where`/`transitive`; the list verb takes only `type`/`limit`/`cursor`) and both return `Page[EntitySummary]` whose every field is a `node` column. Deleting it is blocked one level away: `ctx.list()` is in the job rehydration map, `graph_*` verbs deliberately are **not**, so `ctx.graph.query().items` would be `dict.items`, the bound method — the exact defect `AGENTS.md §2` records as already having bitten. |
| ordered on `node.path`, cursor keyed on path | keeps paging byte-identical to the file-walking version. `path` is a column, so it costs nothing. |
| no `invalidate()` on the interface | caching is deferred entirely. The property that makes a cache possible later without touching one caller is `Entity` being frozen, which is being done anyway. |
| indexes stay an explicit fan-out, not bus subscribers | a write must not return until the indexes are current — that is what lets `create` report a version the graph agrees with. The `ChangeEventBus` stays for job triggers, where "eventually" is correct. |

## Known behaviour changes, each needing a test

1. **`entity_list_`'s `id` will change for some entities.** Today the list verb derives
   `id` as `frontmatter["id"] or stem`; the indexer derives it as path-capture →
   frontmatter → slug → stem, canonicalized. For a folder `085` whose frontmatter says
   `85`, the two verbs disagree today. ADR 0032 says the folder wins, so the swap fixes a
   bug. A differential test running both verbs over one vault must record the diff.
2. **Id minting moves from a vault walk to a graph query.** `_mint_id` currently
   `rglob`s; asking the graph is O(1) but cannot see a file that exists and is not yet
   indexed. Mitigations: minting happens inside the write scope, and `create` already
   fails if the target path exists. Needs a test for the unindexed-file case.
3. **An unchanged write stops re-indexing and stops emitting an event.** Today an
   identical `entity_update` rewrites the file, reindexes it, publishes a change event
   and can fire a job trigger.
4. **An ontology declaring a frontmatter field named `body` becomes invalid.** One new
   validation check on one reserved name.

## Rollout — four OpenSpec changes in sequence

The allowlist is the mechanism that makes this safe: the layer contract lands first
naming every module permitted to import `frontmatter_io` today, and each later step
deletes entries from it. A module that should have been migrated cannot be skipped,
because removing its exemption is part of the step that migrates it.

| # | change | contents |
|---|---|---|
| 1 | layer contract | add a `layers` contract to `[tool.importlinter]`; move `AuditEmitter` out of `core` into services; pass the config root into `VaultLayout` instead of importing the ontology store; move the wire models services import into a neutral module; add the `frontmatter_io` allowlist, initially wide |
| 2 | entity store | promote `Entity`; `EntityStore` + disk adapter + memory adapter; write scope replaces `@serialized_write`; entity verbs migrated one at a time; allowlist shrinks |
| 3 | retrieval | `Retrieval`; `entity_list_` reimplemented over it with the differential test; graph and search verbs stop holding stores; the search verb's index-build decision moves behind `IndexSet` |
| 4 | ask the ontology | the seven `Profile/me.md` sites and the two `Inbox/files` sites resolve by `(type, id)`; `Archive/` and the derived-file exclusions become one declared policy |

## Deferred, deliberately

- **Delete `entity_list_`** — possible once change 3's differential test proves it
  identical, and once `ctx.graph` is rehydrated. Separate change; touching a job-facing
  surface while also moving storage is two arguments at once.
  **Done 2026-09-21 (a2kay-641.5).** `ctx.graph.query` is rehydrated and `ctx.list` is a
  name over it. Two properties of the narrower verb went with it, both deliberately:
  path ordering (`graph.query` keys its cursor on uri) and the `UnknownTypeError` an
  unregistered type raised. The error is not reinstated on `graph.query`, whose contract
  is that a filter matching nothing returns nothing — `where` on an unknown key already
  works that way, and a `type` that raised while a `where` key did not would be the
  inconsistency.
- **Caching in the store** — designed later; nothing built for it now.
- **Splitting `EntityType` into a domain half and a `VaultPlacement` half** — observable
  only once something other than a `Path` crosses between layers, so it follows change 2.
  **Done 2026-09-22 (a2kay-641.6).** `VaultPlacement` is derived from the authored
  `file_pattern` + `shape` rather than becoming a nested `placement:` block: the ontology
  `.yml` is unchanged, since a format migration of every pack and every vault would buy
  nothing a property does not. `template` stayed on `EntityType` — it is what a new entity
  starts as, not where it goes.
- **`owner/` and `mcp/` packages** for the nine orphan top-level modules — imports only,
  any time. **Done 2026-09-22 (a2kay-641.8).** Exactly those nine;
  `verb_derivation.py` stays at the top level, because it serves the CLI surface as much
  as the MCP one and filing it under either would misstate who it is for.
- **The generated verb surface** — already deferred in `docs/design/architecture-2026-09.md`
  with the trigger *"the ctx divergence bites a second time"*. Not reopened. Noted only
  that the restatement count is eight, not two, and that `cli/verbs.py` is a fully
  independent second derivation over the same signatures.
- **Removing the two file re-reads in `graph_validate_vault`** — `id_mismatches` and
  `type_mismatches` re-read every indexed node's file to compare frontmatter against the
  path-derived spelling. Extraction already parses both and throws one away, so this is
  the same fix as change 3 and follows it.


## Tracker

Epic `a2kay-641`, four children in sequence: `a2kay-641.1` layer contract, `.2` entity store,
`.3` retrieval, `.4` ask the ontology. Deferred work is filed under the same epic at P3/P4.

Superseded by this design: `a2kay-pwr` (one derived-file policy → `.4`) and `a2kay-0wn` (its
one surviving TAKE item, `WriteGuard` → `asyncio.Lock`, → `.2`). `a2kay-ryi` was left OPEN:
it deletes `core/surface.py` and `schema.valid_parents`, which no change here touches.

## Documentation to update alongside

- `CONTEXT.md` — `Entity` (promoted, one definition), `EntityStore`, `Retrieval`, with
  change `.2`; `VaultPlacement` when its own change arrives.
- `AGENTS.md` §2 — the layer-returns-its-own-abstraction rule, with change `.2`, when there is
  an abstraction for it to be about.
- `core/vault/layout.py:16-18` and `:231` — both still claim *"v0.1 is bring-your-own-git — we write
  these files but run no git commands"*. `services/sync.py` commits, pulls, resolves merge
  stages and pushes with retry. Corrected in change `.1`.
