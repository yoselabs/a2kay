## Why

`EntityRouter` is 552 lines of verb that is mostly not verb. Between the MCP signature
and the answer it does path resolution, template loading, document composition,
frontmatter assembly, atomic writes, the `if_version` precondition and its conflict
sibling, id minting by `rglob`, attachment storage, container-vs-leaf relocation, and
index refresh. Its two helper mixins carry 699 more lines of the same. Four modules
under `routers/` call `frontmatter_io` directly.

Three costs, all measurable:

**The vault is the only way in.** 143 of 179 test files build a real vault on disk,
because there is no other way to exercise a verb. A test about cardinality has to
write markdown.

**Frontmatter is assembled by callers, and one of them will get it wrong.**
`Document.with_frontmatter` drops every author comment unless handed a *complete*
mapping. Four call sites currently have to remember that. `AGENTS.md` §2 records it as
a trap; the fix is to stop having callers that assemble frontmatter at all.

**An unchanged write is indistinguishable from a real one.** `WriteResult` is
`uri, path, version, warnings` — no did-anything-change flag, which `AGENTS.md` §2
names as part of a returned handle's contract. An agent that re-sends identical content
rewrites the file, re-indexes it, publishes a `ChangeEvent`, and can re-fire a job
trigger. Today that is invisible to every caller.

## What Changes

- **`Entity` moves to `a2kay.core.entity`** and becomes frozen pydantic. It is promoted,
  not invented: the frozen dataclass at `services/validation.py:202` already carries
  `type`, `frontmatter`, `body` and `uri`, and its own docstring already says *"this is
  the unit — not a file, not a payload, and not three loose arguments."* It gains `id`,
  `path` and `version`, and `title` as a **property over frontmatter** — not a field,
  which would be the same value in two places.

  Only the closed stratum is typed. `type`/`id`/`uri`/`path`/`version` are strings a2kay
  constructs itself; `frontmatter` stays an open `Mapping[str, Any]`. That is what keeps
  reads total — the constraint that exists because one job file with
  `timeout_seconds: "5m"` made every job in its directory undiscoverable.

- **`EntityStore` owns every `Path` operation** and all bytes under an entity's
  directory: `get`, `exists`, `compose`, `create`, `save`, `move`, `remove`, `attach`,
  `read_attachment`, and `write()`. Two adapters — `VaultEntityStore` over the
  filesystem and `MemoryEntityStore` for tests.

- **Addressing above the store is `EntityURI` only.** `path` is a value the store
  *returns*; nothing above it constructs or passes one. `EntityURI` already exists and
  is already the `(type, id)` pair, so no new ref type is introduced — it gains
  `core.uri.ref()`, which canonicalizes the id on the way in (ADR 0032), so the four
  sites that each remembered to call `canonical_id` become one that cannot forget.

- **Writes are key-level patches.** `save(ref, set=…, unset=…, body=…)`. The store reads,
  merges key by key, and assembles the complete mapping `yaml_merge` requires. No caller
  assembles frontmatter, so the comment-dropping trap has nowhere left to fire.

- **Writes are idempotent and say so.** `save` compares the merged content against
  current; on a match it writes nothing, re-indexes nothing and publishes no event.
  `WriteResult` gains `changed: bool`. Additive wire change.

- **`async with store.write():` replaces `@serialized_write`.** The lock stays one
  process-wide non-reentrant `asyncio.Lock` and the whole read-check-write of an
  `if_version` precondition stays inside it. Per-call locking is ruled out: a create
  would become three separately-locked writes with another writer able to land between
  them. The `WriteGuard` class docstring — the only written record of the ADR-0029
  reasoning — moves with it.

- **Id minting stops walking the vault.** `_mint_id` currently `rglob`s every `.md` in
  the vault per create. The graph already has the answer.

## Impact

- `frontmatter_io` allowlist loses six entries: `routers.entity`, `routers._entity_helpers`,
  `routers._entity_attachments`, `routers.meta`, `routers.admin`, `services.enrichers`.
- Wire: `WriteResult` gains `changed`. `tests/test_mcp_surface_invariant.py` updates
  deliberately. No verb signature changes.
- Behaviour changes, each with a test: an unchanged write no longer re-indexes or emits;
  minting cannot see an unindexed file (mitigated — minting runs inside the write scope,
  and create already fails when the target path exists); an ontology declaring a
  frontmatter field named `body` becomes invalid.
- Specs touched: `entity-crud`, `optimistic-concurrency`. Bead: `a2kay-641.2`.
