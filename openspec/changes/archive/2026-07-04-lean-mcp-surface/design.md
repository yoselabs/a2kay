# Design — lean-mcp-surface

## Context

Section 3 of the node-model architecture defines the target surface; this change realizes it after Changes 1-5 froze the semantics. The current surface is ~40 verbs (entity: read/exists/list_/next_id/create/update/write_distilled/delete/move/convert/upload/download; graph: backlinks/broken_refs/contains/contained_in/walk/validate_vault/proposed_edges; meta: intro/suggest_profile/write_context_overlay; ontology: list_kinds/describe/register/update/delete_kind/validate_kind; search: search; admin: reconcile/synchronize + CLI-only ops). a2kit 0.43 exposes `surfaces=("cli",)` (`_CLI`) as the real CLI-only mechanism and `canonical_name_override` for tool naming (search already uses it).

## Goals

- The MCP surface is exactly ten tools; everything else is CLI-only or removed.
- `query` covers every use case of the four read verbs it folds, with no raw-SQL/injection surface.
- `create` needs no id for numeric-id kinds and returns the minted id; `next_id` is gone.
- No internal caller breaks (folded/demoted verbs keep their methods).

## Decisions

### D-1 — `query` is a structured filter compiling to parameterized DuckDB

New `GraphStore.query_nodes(*, kind=None, parent_uri=None, backlinks_of=None, outgoing_of=None, where=None, limit, offset) -> list[Node]` and a graph-router `query` verb. Compilation rules, all parameterized (`?` placeholders, never string interpolation):

- `kind` → `WHERE node.kind = ?`
- `parent` (an entity ref → uri) → children: `JOIN edge e ON n.uri = e.source_uri WHERE e.target_uri = ? AND e.edge_kind = 'contained_in'` (the `contains` shape)
- `backlinks_of` (ref → uri) → `JOIN edge e ON n.uri = e.source_uri WHERE e.target_uri = ?` (the `backlinks` shape, source nodes)
- `outgoing_of` (ref → uri) → `JOIN edge e ON n.uri = e.target_uri WHERE e.source_uri = ?` (the `outgoing`/`contained_in` shape, target nodes)
- `where` → for each key, `AND node.<col> = ?`; **keys must be in the whitelist `{kind, id, title, path}`** — an unknown key raises `ValidationError(reason="unknown_filter_field")`. Values bind as parameters.

Multiple filters combine with `AND`. Results paginate via the existing `Page` cursor (offset). The MCP tool schema *is* the self-description; there is no query language, no raw SQL, no Cypher.

Rejected: a raw SQL/where-string passthrough — injection + schema coupling. Rejected: exposing `content_hash`/`uri` as filters — not useful, and `uri` is better served by `read`.

### D-2 — `create` auto-mints; `next_id` is removed; ids stay vault-global

`create`'s `id` stays optional. When `id` (and `slug`) is absent and the kind's `file_pattern` contains a numeric `{id}` or `{n}` placeholder, `create` mints `max(existing numeric id/n for this kind across the whole vault) + 1`, formatted to the pattern's width — the exact rule `next_id` used (which already ignores `parent`; ids are vault-global, never per-parent — §7 item 8). Minting happens inside the `@serialized_write` guard, so no reservation is needed and concurrent creates cannot collide. The minted id is returned in `CreateResult` (already carries `uri`; the id is recoverable from it, but the result will also expose the id explicitly). Slug-only kinds (e.g. `note`, `Notes/{slug}.md`) still require a `slug` or derive it from the title — auto-mint does not apply. `next_id` and `exists` verbs are deleted.

Rejected: id reservation / a separate mint step — unnecessary under the single-writer guard, and reservation invites leaks. Rejected: per-parent id spaces — explicitly killed (§7 item 8); adr's `{n}` remains a vault-global ordinal, matching today's behavior.

### D-3 — `sync` is the canonical name; status moves into `intro`

The `synchronize` method is exposed on MCP as `sync` via `@a2kit.write(canonical_name_override="sync")`. No behavior change; git stays hidden. The separate status surface (ahead/behind/clean/mode from `sync.sync_status`/`readiness`) is folded into `intro`'s output so a cold agent sees sync state without a status verb. `dry_run` on `sync` still previews.

### D-4 — Demote, don't delete; two off-MCP surfaces; enforced and tested

Every non-MCP verb leaves the MCP surface but keeps its method and its capability spec. There are **two** off-MCP surfaces:

- `_CLI = ("cli",)` — off MCP **and** off the HTTP API. Pure operator verbs: `convert`, `contains`, `contained_in`, `proposed_edges`, `suggest_profile`, `reconcile`, all ontology CRUD, `upload`/`download`, and the existing admin ops.
- `_SPOKE = ("api", "cli")` — off MCP but **on the HTTP API**, because the in-serve **loopback jobs** invoke these by canonical name over the internal UDS spoke (a2kit routes only api-listed verbs on that spoke; there is no hidden-route mode). These are `list_`, `write_distilled`, `write_context_overlay`, `backlinks` (and `broken_refs`/`walk`, which share the graph read path). Marking them CLI-only would break `intro-regen`/`profile-regen`, which is exactly the trap the first implementation pass hit.

`exists` and `next_id` are the only true deletions (redundant / folded). `reconcile` is `_CLI`: the reactive-reconcile dispatcher calls the method **in-process** (not over the spoke), so demoting it off the API is safe. `upload`/`download` are `_CLI`; their MCP re-exposure is the security-reviewed `binary-artifacts` change's job. The lean-surface freeze pins **MCP only** — an api-listed-but-mcp-absent verb still satisfies the invariant.

A new `mcp-surface` capability pins the invariant: the MCP-visible tool set is exactly the ten. A test asserts the router `tools` tuples' MCP-visible members equal that set, so a future accidental re-exposure fails CI.

## Surface invariant (the freeze)

```
MCP-visible ≡ { create, update, delete, move, read, search, query, validate_vault, sync, intro }
CLI-only     = everything else that still exists
removed      = { exists, next_id }
```

## Risks

- **`query` misses a fold case** — mitigated by porting each folded verb's test to drive `query` and assert parity.
- **create auto-mint on a slug kind** — guarded: auto-mint only triggers on a numeric `{id}`/`{n}` placeholder; slug kinds keep requiring a slug.
- **A demoted verb had an MCP caller** — audited via the disposition table; internal callers use methods directly, not MCP, so demotion is surface-only.
