## Context

Measured at commit 7add8c4 (the baseline this change is judged against):

| | today |
| --- | --- |
| MCP tools | 13, named `<router>_<verb>` except `search`, `sync` |
| `list_tools()` size | ~25 KB (~6.3k tokens) in every agent context |
| `meta_intro` output schema | 9 KB |
| tools without a description | 6 |
| storage words on the wire | `path`, `frontmatter`, `file`, `line`, `node_uri`, `slug`, `args`, `file_path`, `attachment_*`, `old_path`/`new_path`, `conflict_path` |
| entity resource | raw on-disk markdown |
| instructions | "learn its ontology, ID and path conventions" |

The dependencies do the domain work first: `entity-is-fields-and-meta` gives `Entity =
type · id · parent · fields · body · meta` behind an `EntityStore` that speaks no paths;
`links-as-values` makes a link field a `Link(ref, text)` read back as `{ref, title}`;
`error-catalogue` gives `{code, message, hint, retryable, details}` and `version_conflict`
carrying the current entity; `server-owned-history` deletes `sync`, `@serialized_write` and
intro's git block; `attachments-behind-a-blob-store` puts bytes behind a `BlobStore`. This
change only projects that model onto the wire, the CLI and the job spoke.

## Goals / Non-Goals

**Goals:**

- Ten prefix-free MCP tools, each described and annotated.
- `type/id` is the only address an agent reads or writes.
- One response model per verb, identical on MCP, CLI and spoke, with no storage field.
- `list_tools()` ≤ 12 KB; `intro` output schema ≤ 3 KB.
- Three contract tests that fail the build when any of this regresses.

**Non-Goals:**

- History or restore tools on MCP (later: `entity-restore`).
- Changing what the store, graph or search index hold.
- Backward-compatible aliases for old tool names.
- Editing the owner's vault. Any prompt/skill/constitution fix there is the owner's manual step.

## Decisions

### D1 — The ten tools

Descriptions below are the agent-facing text (final wording may tighten; the snapshot test
pins whatever lands). `ref` is always `type/id`.

| tool | parameters | description |
| --- | --- | --- |
| `intro` | `sections?`, `detail=false`, `max_entities_per_section=5` | Call first. Returns the kinds of entity in this knowledge base and when to use each, how to address one (`type/id`), who the user is, recent activity, skills and rules. |
| `search` | `query`, `limit=8` | Find entities by meaning or exact words. Returns one hit per entity: `ref`, `type`, `title`, the best-matching snippet, `score`. |
| `query` | `type?`, `parent?`, `backlinks_of?`, `outgoing_of?`, `where?`, `limit=50`, `cursor?`, `transitive=true` | List entities by kind, parent, links or field values. Filters combine with AND; unknown fields match nothing. |
| `read` | `ref` | Read one entity: title, fields (links as `{ref, title}`), body, meta (version, timestamps, attachments), backlinks, outgoing links. |
| `create` | `type`, `title`, `id?`, `parent?`, `fields?`, `body?`, `attach?` | Create an entity. Omit `id` to have one minted. Link fields accept `type/id` or a name. Returns its `ref` and version. |
| `update` | `ref`, `title?`, `fields?`, `unset?`, `body?`, `if_version?`, `force=false`, `attach?` | Change an entity: `fields` sets, `unset` removes, `body` replaces. Pass `if_version` from `read` to refuse a stale write. |
| `delete` | `ref`, `if_version?`, `force=false` | Delete an entity. Refused when another entity requires it, unless `force`. Nothing is lost: history keeps it. |
| `move` | `ref`, `parent`, `if_version?`, `force=false` | Put an entity under another parent. Its `ref` and every link to it stay the same. |
| `attachment` | `ref`, `name?`, `format="bytes"` | Get an entity's attachment: bytes (≤1 MiB) or, with `format="link"`, its name, type and size. |
| `feedback` | `situation`, `friction`, `suggestion?`, `kind="ux"` | Report friction: a tool or response that was unhandy, confusing or missing. |

`attach` (on `create`/`update`, same-host only) = `{local_file, name?, media_type?, role?, storage?}`.
It replaces `file_path` + `attachment_name` + `attachment_media_type` + `attachment_role` +
`attachment_storage` (added by `attachments-behind-a-blob-store`):
three fewer top-level properties per write tool, and `file_path` is on the banned list. The
object is dropped from the schema as a whole on a routable bind (same rule as today's
`file_path`).

Off MCP: `validate_vault` (CLI `a2kay graph validate_vault`, an operator report), `sync`
(deleted by `server-owned-history`), `download`/`fetch_resource` (merged into `attachment`).

### D2 — Per-surface naming

| surface | name | who |
| --- | --- | --- |
| MCP | `<leaf>` (`read`) | agents |
| CLI | `a2kay <router> <leaf>` (`a2kay entity read`) | operator |
| spoke | `<router>_<leaf>` (`entity_read`) | bundled and vault jobs |

`VerbMarker.canonical_name_override` is replaced by `mcp_name` (MCP only). `derive_descriptors`
returns the spoke name and a separate `mcp_name` (default: leaf). The MCP server refuses to
build on a duplicate MCP name. The spoke keeps prefixed names because it mounts ~20 verbs across
routers (`graph_backlinks`, `entity_write_distilled`) where leaves would collide, and it is not
agent-facing — `jobsdk` keeps its call names. `attachment` is a new leaf on the entity router.

### D3 — Response shapes (one model per verb, all surfaces)

| verb | returns |
| --- | --- |
| `read` | `EntityRead {ref, type, id, parent, title, fields, body, meta, backlinks, outgoing}` |
| `create` | `CreateResult {ref, version, changed, warnings, emitted: [ref]}` |
| `update`, `move` | `WriteResult {ref, version, changed, warnings}` |
| `delete` | `DeleteResult {ref, dangling_referrers: [ref]}` |
| `query`, `entity.list` | `Page[EntitySummary {ref, type, id, title}]` |
| `search` | `Page[SearchHit {ref, type, title, snippet, score}]` |
| `attachment` | `AttachmentResult {ref, name, media_type, size, bytes?}` |
| `feedback` | `FeedbackResult {id, kind, ts, source_tool}` |
| `intro` | `IntroResult` (D7) |

`meta` = `{created, updated, version, attachments: [{name, media_type, size, role}],
projection?}` from `entity-is-fields-and-meta`. A write result's `unresolved_mentions`, if
`links-as-values` adds it, rides on `WriteResult`/`CreateResult`. Errors are the
`error-catalogue` envelope; the wire-ceiling refusal uses its `attachment_too_large` code.

**Removed from every model**: `path`, `frontmatter`, `file`, `line`, `file_path`, `slug`,
`args`, `conflict_path`, `old_path`, `new_path`, `node_uri`, `uri` (as an entity address),
`filename`, `link.uri`, `EntityRead.version` (moved into `meta`), `where_to_look`,
`TypeLine.location`, `RecentEntity.path`, `InboxFileLine.path`/`origin_path` (the adopted
file's origin stays a field of the `dropped` kind, readable with `read`),
`ContextOverlayResult.path` (spoke-only; becomes `{version}`), `FeedbackResult.path`.

### D4 — `type/id` is the only MCP address

Every entity-addressing argument (`ref`, `parent`, `backlinks_of`, `outgoing_of`) takes
`type/id`; every result names entities as `ref`. The single `ref` argument replaces the
`type` + `id` pair on `read`/`update`/`delete`/`move`/`attachment` — one property instead of
two, and one spelling instead of three (`type`+`id`, `type/id`, `kay://…`). `create` keeps
`type` and optional `id`, because it names an entity that does not exist yet. `kay://` stays
the graph's internal node key and the MCP resource URI scheme (a resource needs a URI); it
never appears in a tool argument or result.

### D5 — Operator `admin locate`

`a2kay admin locate <type/id>` (CLI only, never MCP or spoke) prints the entity's vault-relative
file, its attachment location, and its graph node URI. It is the one place a path is a result,
and it exists so removing paths from the wire does not remove them from the operator.

### D6 — Annotations

| tool | readOnly | destructive | idempotent |
| --- | --- | --- | --- |
| `intro`, `search`, `query`, `read`, `attachment` | true | false | true |
| `create`, `feedback` | false | false | false |
| `update` | false | true | true |
| `delete` | false | true | true |
| `move` | false | false | true |

`openWorldHint=false` everywhere (the vault is a closed world). Annotations and descriptions are
declared on the verb marker, next to `mcp_name`, and read by `mcp/server.py`.

### D7 — `intro` shrinks

- Remove `where_to_look` and `TypeLine.location` (files are storage).
- `sync` is already gone (`server-owned-history`).
- `memory.recent`, `inbox.files`, `verification.proposals` rows carry `ref` + `title`, not paths
  or URIs.
- `stats` gains `unindexed_files`.
- Optional sections serialize as omitted, not `null`, where the model allows it.
- Target: `intro` output schema ≤ 3 KB (from 9 KB), asserted by test; L0 manifest ceiling stays.

### D8 — The entity resource renders from the entity

`kay://entity/{type}/{id}` renders `read`'s model: `# <title>`, `ref`, a field list (links as
`type/id` + title), attachment names, then the body. `read_entity_markdown` (a file read) is no
longer called by the resource. The browse tier shows `ref | title`; the index shows types,
counts and "call `read(ref)` or read `kay://entity/{type}/{id}`".

### D9 — Instructions text

```
This is a personal knowledge base of typed entities. Call `intro` first: it lists the
kinds of entity, when to use each, and how to address one (`type/id`). If a tool or
response is unhandy, confusing or missing something, report it with `feedback`.
```

`A2KAY_MCP_INSTRUCTIONS` still wins. The existing spec text naming `A2KIT_MCP__INSTRUCTIONS` is
stale (code reads `A2KAY_MCP_INSTRUCTIONS`); the delta corrects it.

### D10 — Search returns entities

Chunks are ranked as today (BM25 + vector, RRF), then grouped by owning entity; the best chunk
gives the snippet; `limit` counts entities. A statement chunk counts for its subject entity.
Chunks with no owning entity are dropped from results. `stats.unindexed_files` tells the agent
such content exists; the vault migration (bead `a2kay-e2l`) adopts calls/journals into kernel
kinds so they become entities. The unused `scope` parameter is removed.

### D11 — Jobs follow the new models

`jobsdk/ctx.py` keeps its method names and spoke call names; its argument and return types
become the new models (`ctx.read(ref)`, `ctx.update(ref, fields=, unset=)`, `ctx.create(type,
title, fields=)`), and the rehydration map covers them. Bundled jobs:

- `adopt_inbox`: `create(..., fields=..., attach={"local_file": ...})`.
- `extract_shared_sources`: `create(type="source", id=, title=, fields=)`; no `slug`.
- `project_attachment`: reads `entity.meta.projection` instead of
  `frontmatter["projection_status"]`, and gets the source bytes from `ctx.attachment(ref, name)`
  instead of `vault_root / entity.path`. Over the spoke the bound is the attachment store cap,
  not the 1 MiB agent-wire ceiling (resource-retrieval).
- `intro_regen`, `profile_regen`: title reads only; unaffected beyond types.

### D12 — Three contract tests

1. **Vocabulary scan** (`tests/contracts/test_mcp_vocabulary.py`): walk every input and output
   schema from the live `list_tools()` (including `$defs`) and fail on a property named `path`,
   `frontmatter`, `file`, `file_path`, `old_path`, `new_path`, `args`, `slug`, `conflict_path`
   or `node_uri`. Also: no result string starting `kay://` on a seeded call of each tool.
2. **Snapshot + budget** (`tests/contracts/test_mcp_tool_list.py`): compact-JSON
   `list_tools()` equals the committed snapshot, and is ≤ 12,288 bytes; `intro`'s output schema
   ≤ 3,072 bytes; every tool has a description and all four annotations.
3. **Import-linter** (`pyproject.toml`): one `forbidden` contract, sources = every non-`core`
   package, forbidden = `core.frontmatter_io`, `core.document`, `core.file_pattern`, ignore list
   limited to `a2kay.services.files.*`. It replaces the frontmatter_io allowlist contract and
   the file_pattern contract. Today's non-`files` importers, and where they go:
   `services/feedback_store.py` (writes through `services.files.documents`),
   `services/validation.py` (its parse-error need came from the pre-commit gate, deleted by
   `server-owned-history`; baseline seeding asks the file storage for unparseable files),
   `routers/meta.py` (`write_context_overlay` calls `services.files.documents`),
   `services/entity_store_memory.py` (holds fields, not `Document`, after
   `entity-is-fields-and-meta`).

The old surface tests (`test_mcp_surface_invariant.py`, `routers/test_mcp_surface.py`,
`routers/test_wire_type_param.py`, `test_file_path_same_host_gate.py`) are rewritten to the ten
names and `ref`/`attach`.

### D13 — Big-bang switch

No aliases. One owner, one client set; an alias would double the budget this change exists to
cut. Before the switch the **owner** runs, by hand, a read-only grep of the vault's
`.a2kay/prompt.md`, `.a2kay/skills/`, `.a2kay/constitution.md` and any agent skill directories
for the old names (`entity_`, `graph_`, `meta_`, `download`, `fetch_resource`, `validate_vault`,
`sync`, `file_path`, `frontmatter`, `node_uri`) and edits what it finds. The implementing agent
prints the command in the handover and never edits the real vault (AGENTS.md §2).

## Risks / Trade-offs

- **Earlier deltas on the same requirements.** `server-owned-history`,
  `attachments-behind-a-blob-store`, `entity-is-fields-and-meta` and `error-catalogue` modify
  some of the same discovery-handshake, mcp-surface, entity-attachments, entity-crud and
  self-correcting-errors requirements; tasks 0.1a–0.1i name each one. Their substance is
  already merged into this change's blocks. This change lands last; before archiving,
  rebase its MODIFIED blocks on the then-current main specs (`openspec validate --strict` fails
  on a missing header, not on stale prose, so re-read each block).
- **`ref` replacing `type`+`id`** breaks every existing client call, not only renamed tools →
  accepted under D13; the snapshot shows the full break in one diff.
- **One hit per entity** hides a second relevant chunk in the same entity → the snippet is the
  best chunk and `read` returns the body.
- **12 KB budget may bind** once descriptions are written well → descriptions stay one or two
  sentences; `where` values and nested output models are the first place to trim.
- **Spoke ceiling differs from MCP ceiling** for `attachment` → same model, different bound;
  stated in the spec so it is not read as drift.
