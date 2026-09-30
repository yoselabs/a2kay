## Why

The agent that uses a2kay over MCP should see entities, fields, links and kinds. Today it sees
the storage: 13 tools named `<router>_<verb>`, about 25 KB of schema (~6.3k tokens) in every
agent context, `path`, `frontmatter`, `file`/`line`, `slug`, `args`, `old_path`/`new_path` in
arguments and results, a resource that returns the raw file, and instructions that tell the
agent to "learn its ID and path conventions". Six tools have no description; `intro`'s output
schema alone is 9 KB. The four changes this one depends on (`server-owned-history`,
`entity-is-fields-and-meta`, `links-as-values`, `error-catalogue`) move the domain model off
files; this change is the last step, which puts that model on the wire.

## What Changes

- **BREAKING** The MCP tool set becomes eight prefix-free tools: `intro`, `find`, `read`,
  `create`, `update`, `delete`, `attachment`, `feedback` (Alex, 2026-10-01). `find` merges
  `search` and `query`: text, filters, or both, returning entities. `move` becomes
  `update(parent=…)`. `sync` and `validate_vault` leave MCP (`validate_vault` stays a CLI operator
  report behind `a2kay doctor`; `sync` is already deleted by `server-owned-history`). `download`
  and `fetch_resource` merge into `attachment`.
- `intro(kind=…)` returns one kind's structure: its fields (type, required), `when_to_use`, parent
  and child kinds with their `when_to_use`. The constitution stays in plain `intro()`, which a
  session calls first. `ontology.describe` stays CLI-only.
- A write refused for its fields (`undeclared_field`, `required_field`, `type_coerce`,
  `link_format`, `link_target`) carries the `intro(kind=…)` output in the error, so the agent
  corrects it without another call.
- **BREAKING** MCP tool names carry no router prefix. The CLI keeps `a2kay <router> <verb>`;
  the internal job spoke keeps `<router>_<verb>`.
- **BREAKING** `type/id` (a `ref`) is the only address an MCP tool takes or returns. `kay://`
  stays internal; MCP resource URIs are the one place it appears, because the protocol needs a
  URI there.
- **BREAKING** One response model per verb, on every surface. No `path`, `frontmatter`,
  `file`, `file_path`, `slug`, `args`, `conflict_path`, `old_path`/`new_path` or `node_uri` in
  any MCP argument or result. `read` returns `{ref, type, id, parent, title, fields, body,
  meta, backlinks, outgoing}`.
- **BREAKING** `update` takes `fields` and `unset`; `create` takes `fields` (no `slug`,
  `frontmatter` or `args`); `move` is reparent-only (`parent`); a local file is attached with
  one `attach` object instead of `file_path` + three `attachment_*` parameters.
- **BREAKING** `search` returns entities only (`ref`, `type`, `title`, `snippet`, `score`), one
  hit per entity. `intro.stats.unindexed_files` counts markdown that exists but is no entity.
- `query`'s `where` loses the `path` key; its rows are `{ref, type, id, title}`.
- `feedback` returns the record's `id`, not its path.
- Every MCP tool gets an agent-facing description and MCP annotations (`readOnlyHint`,
  `destructiveHint`, `idempotentHint`, `openWorldHint`).
- `intro` shrinks: no `where_to_look`, no per-type `location`, no paths in `memory`/`inbox`.
- The `kay://entity/{type}/{id}` resource renders from the entity, not the file.
- The connect-time instructions stop teaching path conventions.
- Operators get a CLI-only `a2kay admin locate <type/id>` for "which file is this".
- Three contract tests hold the line: a vocabulary scan of the live MCP tool list, a
  `list_tools()` snapshot with a 12 KB budget, and an import-linter rule that only
  `a2kay.services.files` imports `core.frontmatter_io`, `core.document` and `core.file_pattern`.
- Big-bang switch: no aliases for the old names. Before switching, the owner greps the vault's
  prompt, skills and constitution text for old tool names (a manual step; the agent never edits
  the real vault).

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `mcp-surface`: the ten-tool set; prefix-free names; `type/id` addresses; no storage
  vocabulary; size budget; descriptions and annotations; `attach` replaces `file_path`.
- `fastmcp-native-composition`: tool names are derived per surface.
- `mcp-resources`: the entity resource renders from the entity; browse rows carry `ref`.
- `resource-retrieval`: `attachment` replaces `download` + `fetch_resource`; a link carries
  `ref` + `name`.
- `entity-attachments`: `attachment` replaces `download`; `attach` replaces `file_path`.
- `discovery-handshake`: intro shape and size; tool description and instructions without path
  conventions; `stats.unindexed_files`.
- `vault-search`: hits are entities.
- `entity-crud`: read/create/update/delete/move shapes; `unset`; listing rows without `path`.
- `graph-index`: `query`'s `where` has no `path` key; rows are refs.
- `feedback-loop`: the tool is `feedback` and returns an id.
- `self-correcting-errors`: the wrong-input examples name `query` and `attachment`.
- `layer-contract`: markdown, document and file-pattern modules have one importer outside
  `core`.

`intro-regen` is not affected: the job writes the context overlay over the spoke and reads
only titles.

## Impact

- Code: `verb_derivation.py`, `mcp/server.py`, `mcp/resources.py`, `routers/entity.py`,
  `routers/graph.py`, `routers/meta.py`, `routers/search.py`, `routers/admin.py`,
  `wire/models.py`, `services/discovery.py`, `services/feedback_store.py`, `app.py`,
  `serve.py`, `jobsdk/ctx.py`, the bundled jobs, `pyproject.toml` (import-linter).
- Tests: the surface-invariant, wire-param, same-host gate, resource, intro-budget and
  jobs loopback tests are rewritten; three contract tests added.
- Consumers: every MCP client prompt, skill or constitution naming an old tool breaks. The
  owner's vault text is checked by hand before the switch.
- Depends on `server-owned-history`, `attachments-behind-a-blob-store`,
  `entity-is-fields-and-meta`, `links-as-values`, `error-catalogue`; lands last.

## Order

Depends on `error-catalogue`; followed by nothing (last). Binding implement/archive order: 1 `server-owned-history` → 2 `attachments-behind-a-blob-store` → vault migration → 3 `entity-is-fields-and-meta` → 4 `links-as-values` → 5 `error-catalogue` → 6 `mcp-wire-v2`.
