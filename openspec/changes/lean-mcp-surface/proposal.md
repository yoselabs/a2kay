# Lean MCP surface

## Why

v0.1 exposes ~40 verbs across six routers to every MCP client. Design section 3 (node-model architecture) sets the target: a small, self-describing, guarded agent surface of ~10 tools, with operator/power verbs moved CLI-only and redundant verbs removed. Changes 1-5 settled the semantics (composition, field validation, shape, identity, two-gate validation); this change freezes the public surface on top of them. It is deliberately last so no earlier change has to guess the final shape.

The lean surface is not cosmetic: a tool earns its place only if it does something a raw file read/write can't. `query` replaces four separate read verbs with one structured filter; `create` auto-mints ids so `next_id` disappears; `sync` is the one integrity verb and status moves into `intro`. Fewer, sharper tools mean a cold agent orients faster and has less surface to misuse.

## What Changes

**The frozen MCP surface (exactly these ten tools):**

```
   WRITE       create · update · delete · move
   READ        read · search · query
   INTEGRITY   validate_vault · sync
   ORIENT      intro
```

- **`query` (new)** — `query({kind?, parent?, backlinks_of?, outgoing_of?, where?, limit?, cursor?})` compiling to safe, parameterized DuckDB over the node/edge tables. It folds `list_` (by `kind`), `contains` (by `parent`), `backlinks` (by `backlinks_of`), and `outgoing`/`contained_in` (by `outgoing_of`). `where` filters on a **whitelist** of node columns only (`kind`, `id`, `title`, `path`); no raw SQL, no injection surface. Returns a paginated `Page[EntitySummary]`.
- **`create` auto-mints ids** — `id` becomes optional. For a kind whose `file_pattern` carries a numeric `{id}`/`{n}` placeholder, `create` mints the next vault-global-per-kind number (the exact logic `next_id` used today, ids stay vault-global — §7 item 8, no per-parent id spaces, no reservation) inside the write guard and returns it. Slug-only kinds still take a `slug` (or derive it). `next_id` is removed.
- **`sync`** — the existing `synchronize` is exposed under the canonical MCP name `sync` (via `canonical_name_override`, as `search` already does); git stays fully hidden. Sync **status** (ahead/behind/clean/mode) moves into `intro` so there is no separate status verb.
- **`exists` removed** — redundant (`read`/`query` answer it).
- **Everything else leaves the MCP surface.** Pure operator verbs go CLI-only (`surfaces=("cli",)` — off MCP and off the HTTP API). Verbs the in-serve **loopback jobs** invoke over the internal spoke (`list_`, `write_distilled`, `write_context_overlay`, `backlinks`) stay on the **API** surface too (`surfaces=("api","cli")`, `_SPOKE`) so the job transport keeps working; they are still absent from MCP. Either way the methods and their specs stay; only MCP visibility is removed.

**Per-verb disposition (every current verb):**

| Verb (router) | Disposition | Note |
|---|---|---|
| read, create, update, delete, move (entity) | **MCP** | create gains auto-mint |
| search (search) | **MCP** | unchanged |
| validate_vault (graph) | **MCP** | unchanged |
| synchronize (admin) | **MCP as `sync`** | status → intro |
| intro (meta) | **MCP** | + ontology + sync status |
| query (graph, new) | **MCP** | folds the four reads below |
| next_id (entity) | **removed** | folded into create |
| exists (entity) | **removed** | redundant |
| list_, backlinks, broken_refs, walk (entity/graph) | **API+CLI (off MCP)** | `query` is the MCP read path; kept on `api` for the loopback-job spoke (`_SPOKE`) |
| contains, contained_in, proposed_edges (graph) | **CLI-only** | query is the MCP read path; operators only |
| convert (entity) | **CLI-only** | bulk migration; D7 |
| write_distilled (entity) | **API+CLI (off MCP)** | job-invoked over the spoke (`_SPOKE`) |
| upload, download (entity) | **CLI-only** | MCP exposure waits for the `binary-artifacts` security change |
| suggest_profile (meta) | **CLI-only** | specialized |
| write_context_overlay (meta) | **API+CLI (off MCP)** | job-invoked over the spoke (`_SPOKE`) |
| list_kinds, describe, register, update, delete_kind, validate_kind (ontology) | **CLI-only** | ontology CRUD off MCP (intro exposes the ontology); redesigned `create_kind`/`update_kind` deferred |
| reconcile (admin) | **CLI-only** | agents call `sync`; internal callers unaffected |
| all other admin verbs | **CLI-only** | already CLI-only |

## Impact

- Affected specs: `entity-crud` (create auto-mint; remove next_id/exists), `graph-index` (new `query`; the folded reads become CLI-only), `vault-sync` (`sync` canonical name; status→intro), and a new `mcp-surface` capability that pins the exact ten-tool invariant. `intro-regen` (sync status in intro).
- Affected code: all `routers/*.py` (surface annotations + tools tuples), `services/graph_store.py` (unified `query_nodes` compilation), `routers/graph.py` (`query` verb), `routers/entity.py` (create auto-mint, delete next_id/exists), `routers/admin.py` (`sync` name, status in intro path), `routers/meta.py` (intro surfaces sync status).
- Judgment calls flagged for veto: (a) the four folded read verbs are **CLI-only, not hard-deleted** (working, tested code kept for operators; query is the sole MCP read path); (b) `upload`/`download` go **CLI-only now**, with MCP re-exposure deferred to the security-reviewed `binary-artifacts` change; (c) `reconcile` goes CLI-only (the reactive spoke still calls the method directly, not via MCP). Depends on Changes 1-5 (all landed); best last.
