## Context

Measured at commit 7add8c4 (the baseline this change was first judged against):

| | 7add8c4 |
| --- | --- |
| MCP tools | 13, named `<router>_<verb>` except `search`, `sync` |
| `list_tools()` size | ~25 KB (~6.3k tokens) in every agent context |
| `meta_intro` output schema | 9 KB |
| tools without a description | 6 |
| storage words on the wire | `path`, `frontmatter`, `file`, `line`, `node_uri`, `slug`, `args`, `file_path`, `attachment_*`, `old_path`/`new_path`, `conflict_path` |
| entity resource | raw on-disk markdown |
| instructions | "learn its ontology, ID and path conventions" |

Re-measured at bc1e6b4 (2026-10-04, after the wave-1 changes; fresh vault, in-process
`fastmcp.Client`, compact JSON of `list_tools()`, nulls excluded):

| | bc1e6b4 |
| --- | --- |
| MCP tools | 12 (`sync` gone; every tool described) |
| `list_tools()` | 23,411 B |
| of which output schemas | 13,387 B (57 %); `meta_intro` alone 6,316 B |
| of which input schemas / descriptions | 4,268 B / 4,406 B |
| `list_tools()` without output schemas | 9,832 B |

Already on main, and carried into this change rather than re-specified from scratch:
`graph_query` has `order`, operator suffixes on `where` keys, partial dates as spans,
`total` and a query-bound `k2.` cursor, and refuses an unknown type, field, enum value,
operator or order (typed-index-and-order). `search` returns one hit per entity in the tiers
`name|text|related` with `hits` and an exact `total` (search-matches). `entity_read` caps
links at 20 each way with `link_counts`, budgets the body at 24K with an `outline` and a
`section` argument, refuses an unknown section, and shows defaults with `meta.defaulted`;
`intro.user` reports `ok|fallback|missing` with a `fix`; the menu carries counts, inline
kinds as `items`, and `empty` (read-size-and-defaults). Every tool is described and no
description names a dotted verb (tool-descriptions-and-index-scalars).

The dependencies do the domain work first: `entity-is-fields-and-meta` gives `Entity =
type · id · parent · fields · body · meta` behind an `EntityStore` that speaks no paths;
`links-as-values` makes a link field a `Link(ref, text)` read back as `{ref, title}`;
`error-catalogue` gives `{code, message, hint, retryable, details}` and `version_conflict`
carrying the current entity; `server-owned-history` deletes `sync`, `@serialized_write` and
intro's git block; `attachments-behind-a-blob-store` gives one set of attachment rules, a
`sha256` per entry, and binaries in git LFS. This change projects that model onto the wire,
the CLI and the job spoke, and takes the breaking half of the 2026-10-04 agent review
(`docs/research/mcp-feedback/README.md`, wave 3 item 14).

## Goals / Non-Goals

**Goals:**

- Eight prefix-free MCP tools, each described and annotated.
- `type/id` is the address every result returns; an addressing argument also accepts a name
  that exactly one entity answers to.
- One response model per verb, identical on MCP, CLI and spoke, with no storage field.
- `list_tools()` ≤ 12 KB, paid for by publishing no output schemas.
- Every everyday question an agent asks has one call, and a benchmark case checks it
  (proposal "Agent questions").
- Five contract tests that fail the build when any of this regresses.

**Non-Goals:**

- History or restore tools on MCP (later: `entity-restore`).
- Sensitivity. `entity-sensitivity` (bead a2kay-4jm) is not built; this change adds no
  `sensitive` parameter or field. When it lands it filters `find`, `read`, `intro.map` and
  the resources, and may add `omitted_sensitive` to `map`; nothing here fixes its shape in advance.
- SQL or `consult` (wave 4, gated on a re-run of the agent eval).
- Backward-compatible aliases for old tool names.
- Editing the owner's vault. Any prompt/skill/constitution fix there is the owner's manual step.

## Decisions

### D1 — The eight tools

Descriptions below are the agent-facing text (final wording may tighten; the snapshot test
pins whatever lands). A ref is `type/id`; an addressing argument also takes a name (D4).

| tool | parameters | description |
| --- | --- | --- |
| `intro` | `kind?`, `sections?`, `detail=false`, `max_entities_per_section=5` | Call first. Who the owner is, the kinds of entity with counts, what is live and new, and the one call for common questions. `intro(kind=…)` returns one kind's fields and where it fits. |
| `find` | `text?`, `type?`, `parent?`, `backlinks_of?`, `outgoing_of?`, `edge?`, `where?`, `order?`, `facet?`, `limit=20`, `cursor?`, `transitive=true` | Find entities by words, ids, kind, parent, links or field values, in one call. `where` keys take `>=`, `<`, `!=` …; dates may be partial (`"2026-07"`). `order="-when"` sorts by when it happened. Returns rows and `total`; `facet` counts rows by one field. An unknown kind, field or value is refused with the valid ones. |
| `read` | `ref`, `section?` | Read one entity: title, its ancestors, fields (links as `{ref, title}`, defaults filled in), body, meta, and up to 20 links in and out with titles and edge names. More links: `find(backlinks_of=…, edge=…)`. A long body comes back as its lead and an outline; pass `section` for one part. |
| `create` | `type`, `title`, `id?`, `parent?`, `fields?`, `body?`, `attach?` | Create an entity. Omit `id` to have one minted. Link fields accept `type/id` or a name. Safe to retry after a timeout: an identical create within 15 minutes returns the first entity. |
| `update` | `ref`, `version`, `title?`, `parent?`, `fields?`, `unset?`, `body?`, `force=false`, `attach?` | Change an entity: `fields` sets, `unset` removes, `body` replaces, `parent` moves it (its ref and links stay). `version` comes from `read`; a stale one is refused with the current entity. |
| `delete` | `ref`, `version?`, `force=false` | Delete an entity. Refused when another entity requires it, unless `force`. History keeps it. |
| `attachment` | `ref`, `name?`, `format="bytes"` | Get an entity's attachment: bytes (≤1 MiB) or, with `format="link"`, its name, type and size. |
| `feedback` | `situation`, `friction`, `suggestion?`, `kind="ux"` | Report friction: a tool or response that was unhandy, confusing or missing. |

`attach` (on `create`/`update`, same-host only) = `{local_file, name?, media_type?, role?}`.
It replaces `file_path` + `attachment_name` + `attachment_media_type` + `attachment_role`.
The object is dropped from the schema as a whole on a routable bind (same rule as today's
`file_path`).

Off MCP: `validate_vault` (CLI operator report), `sync` (deleted by `server-owned-history`),
`download`/`fetch_resource` (merged into `attachment`), `move` (merged into `update(parent=)`),
`search` (its text matching moves into `find`; its any-word similarity path stays on the spoke and CLI,
D16), `query` (it *is* `find` on MCP, D14).

### D2 — Per-surface naming

| surface | name | who |
| --- | --- | --- |
| MCP | `<leaf>` or the verb's `mcp_name` (`read`, `find`) | agents |
| CLI | `a2kay <router> <leaf>` (`a2kay entity read`, `a2kay graph query`) | operator |
| spoke | `<router>_<leaf>` (`entity_read`, `graph_query`) | bundled and vault jobs |

`VerbMarker.canonical_name_override` is replaced by `mcp_name` (MCP only). `derive_descriptors`
returns the spoke name and a separate `mcp_name` (default: leaf). The MCP server refuses to
build on a duplicate MCP name. The graph router's `query` verb declares `mcp_name="find"`, so
the spoke and `jobsdk` keep `graph_query`/`ctx.query`. `attachment` is a new leaf on the entity
router. The entity router's `move` leaf is deleted on every surface; reparenting is `update`.

### D3 — Response shapes (one model per verb, all surfaces)

| verb | returns |
| --- | --- |
| `read` | `EntityRead {ref, type, id, title, ancestors, fields, body, meta, outline?, links, link_counts?}` (D19) |
| `create` | `CreateResult {ref, version, changed, warnings, emitted: [ref]}` |
| `update` | `WriteResult {ref, version, changed, warnings}` |
| `delete` | `DeleteResult {ref, dangling_referrers: [ref]}` |
| `find` (`graph_query`), `entity.list` | `FindPage {items: [EntityRow], total, next_cursor?, facets?}` |
| `attachment` | `AttachmentResult {ref, name, media_type, size, bytes?}` |
| `feedback` | `FeedbackResult {id, kind, ts, source_tool}` |
| `intro` | `IntroResult` (D7) |
| `search` (spoke and CLI only, D16) | `SearchPage[SearchHit {ref, type, title, snippet, score, match?, hits?}]` |

`EntityRow` = `{ref, type, id, title, when?, when_source?, derived_from?, summary?, match?, snippet?, hits?}`:
`when`/`when_source` as main's query rows carry them; `summary` per D14; `match`, `snippet`,
`hits` only when `text` was given; `derived_from` is the owner's ref on a row for an inline
item, as main has it (collapsing such a row into its owner with a `via` is a later change,
06 §4.3). `facets` = `{field, values: [{value, count}]}`.

`meta` = `{created, updated, version, attachments: [{name, media_type, size, role}],
projection?, defaulted?, truncated?}`. A write result's `unresolved_mentions`, if
`links-as-values` adds it, rides on `WriteResult`/`CreateResult`. Errors are the
`error-catalogue` envelope; the wire-ceiling refusal uses its `attachment_too_large` code.

**Removed from every model**: `path`, `frontmatter`, `file`, `line`, `file_path`, `slug`,
`args`, `conflict_path`, `old_path`, `new_path`, `node_uri`, `uri` (as an entity address),
`filename`, `link.uri`, `EntityRead.version` (moved into `meta`), `EntityRead.parent`,
`backlinks` and `outgoing` (now `ancestors` and `links`, D19), `where_to_look`,
`TypeLine.location`, `RecentEntity.path`, `UserSection.source`, `MemorySection` (replaced by
`map`, D7), `StatsSection.per_type` (folded into the menu's `count`), `SearchHit.score` and
`SearchHit.file`/`line` (MCP), `ContextOverlayResult` (the context overlay is retired, D7),
`FeedbackResult.path`.

### D4 — Results return `type/id`; arguments also accept a name

Every result names entities as `ref` = `type/id`. Every entity-addressing argument — `ref`
(`read`, `update`, `delete`, `attachment`), `parent` (`create`, `update`, `find`),
`backlinks_of` and `outgoing_of` (`find`) — takes `type/id`, or a name: a string equal,
ignoring case, to an entity's id, title, alias or legal name (the graph's `node_key`, the
keys link binding already uses). Exactly one entity answering → that entity. Several →
`ambiguous_ref` with `details.argument`, `details.text` and up to ten `candidates[{ref,
title}]`. None → `not_found` whose hint says old codes are aliases and to try
`find(text=…)`. A `type/id` that names no entity is `not_found`, never re-tried as a name.

The single `ref` argument replaces the `type` + `id` pair: one property instead of two.
`create` keeps `type` and optional `id`, because it names an entity that does not exist yet.
`kay://` stays the graph's internal node key and the MCP resource URI scheme; it never appears
in a tool argument or result. Alex, 2026-10-04 (review §6.3): "Open R189" is one call.

### D5 — Operator `admin locate`

`a2kay admin locate <type/id>` (CLI only, never MCP or spoke) prints the entity's vault-relative
file, its attachment location, and its graph node URI. It is the one place a path is a result.

### D6 — Annotations

| tool | readOnly | destructive | idempotent |
| --- | --- | --- | --- |
| `intro`, `find`, `read`, `attachment` | true | false | true |
| `create`, `feedback` | false | false | false |
| `update` | false | true | true |
| `delete` | false | true | true |

`openWorldHint=false` everywhere. `create` stays non-idempotent (two different calls are two
entities); its dedupe (D15) is stated in its description. Annotations and descriptions are
declared on the verb marker, next to `mcp_name`, and read by `mcp/server.py`.

### D7 — `intro`: identity, a map, a menu, one kind

Sections: `copilot`, `user`, `map`, `skills`, `ontology` (the menu), `empty`, `stats`,
`constitution`, `asks`. No `where_to_look`, `memory`, `inbox`, `verification` or git
element. An unknown name in `sections` is refused (`invalid_argument`, `argument="sections"`,
`allowed`), not ignored.

- **`user`** stays as main has it (`ok|fallback|missing`, `fix` when not `ok`); `source` is
  dropped and `fix` names `create(type="profile", id="me", …)`.
- **`map`** is computed from the graph on each call — no LLM, no job, no persisted state:
  - `kinds`: top 6 kinds by count at L0, all at L1, each `{kind, count, live?, recent}`.
    `recent` = up to 2 (L0) or 5 (L1) `{ref, title, when}` by `when` descending, the same
    order path `find(order="-when")` uses. Inline kinds are not listed.
  - `live`: the number of the kind's entities whose status is in the kind's `live` class
    (D17); absent when the kind declares no classes.
  - `routes`: `[{ask, call}]` — static templates in code, one per everyday question
    (proposal "Agent questions"), rendered only when the kinds and fields they name exist in
    this vault. A contract test executes every rendered `call` against a fixture vault.
- **menu** (`ontology` + `empty`) = the registered kinds joined to their counts, as main has
  it. `stats` keeps `nodes_total`, `broken_refs` and gains `unindexed_files`; `per_type` is
  gone (the menu's `count` is the one enumeration).
- **`intro(kind=…)`** returns that kind alone: `when_to_use`, `time`, `summary`, its fields
  (`{name, type, required, default?, enum?, classes?, targets?}`, an inline kind as a field
  whose `fields` are the inline kind's), and its parent and child kinds with their
  `when_to_use`. An unknown kind is `unknown_type`. `ontology.describe` stays CLI-only.
- A write refused for its fields (`validation_failed`, `link_target_kind`) carries the same
  structure in `details.kind`, so the agent corrects it without another call. This adds one
  `details` field to those two catalogue codes.
- **`kay://intro`**: an MCP resource rendering the L0 `IntroResult` as markdown. Additive;
  the tool stays, because no known Claude client fetches a resource unprompted (06 §4.4).
- **`intro_regen` is retired** with the context overlay it wrote: `map` replaces the
  `memory.context` brief it fed, and its input sample was wrong by design (06 §4.2; Alex
  §6.7). `profile_regen` stays (it feeds `user` at L1 only).

### D8 — The entity resource renders from the entity

`kay://entity/{type}/{id}` renders `read`'s model: `# <title>`, `ref`, a field list (links as
`type/id` + title), attachment names, then the body. The browse tier shows `ref | title`; the
index shows types, counts and "call `read(ref)` or read `kay://entity/{type}/{id}`".

### D9 — Instructions text, with the owner line

```
Personal knowledge base of <owner title> (<role>, <employer title>). Typed entities,
addressed type/id. Call `intro` first: kinds and counts, what is live and new, and the one
call for common questions. Report friction with `feedback`.
```

The owner line comes from the profile kernel (`profile/me`): its title, and `role` and
`employer` when the kernel carries them — never `legal_name`, never the body. Without a kernel
the line reads "No owner profile yet; `intro` explains how to add one." The text is computed
deterministically (no LLM) when a session initializes, falling back to server start if the
transport cannot recompute it per session; it stays ≤ 600 characters so it survives a client
truncating several servers' instructions. `A2KAY_MCP_INSTRUCTIONS` still wins. Alex §6.8
accepted the owner line in every connected session.

### D10 — `find(text=…)` is main's search, as entities

Text matching is main's tiered search: one row per entity, `match` `name|text|related`,
`hits`, exact `total` over `name` + `text`, digit-keeping keyword index, identifier-only
queries never embed. On the wire it loses `score` (a fused rank, meaningless as a number),
`mode`, `file`, `line` and `node_uri`; `kinds` becomes `type`. Filters apply before ranking.
With `order` given, `order` applies over `name` + `text` and `related` is dropped (a sorted
list of near-misses means nothing). Chunks with no owning entity are not returned;
`stats.unindexed_files` says such content exists. `snippet` is the window around the first
matched term in the best chunk.

### D11 — Jobs follow the new models

`jobsdk/ctx.py` keeps its method names and spoke call names; its argument and return types
become the new models (`ctx.read(ref)`, `ctx.update(ref, fields=, unset=, parent=)`,
`ctx.create(type, title, fields=)`, `ctx.query(...)` → `FindPage`), and the rehydration map
covers them. `ctx.move` is deleted (no bundled job calls it). `ctx.search(text, kinds?,
mode?, limit)` keeps its signature; its hits carry `ref` (D16). Bundled jobs:

- `adopt_inbox`: `create(..., fields=..., attach={"local_file": ...})`.
- `extract_shared_sources`: `create(type="source", id=, title=, fields=)`; no `slug`.
- `project_attachment`: reads `entity.meta.projection`, gets the source bytes from
  `ctx.attachment(ref, name)`; over the spoke the bound is the attachment store cap.
- `match_evidence`: `ctx.search(..., mode="lex")` hits carry `ref` and `score` instead of
  `node_uri` and `score`.
- `intro_regen`: deleted (D7). `profile_regen`: title reads only.

### D12 — Five contract tests

1. **Vocabulary scan** (`tests/contracts/test_mcp_vocabulary.py`): walk every input schema
   from the live `list_tools()` (including `$defs`) and every result of a seeded call of each
   tool; fail on a property named `path`, `frontmatter`, `file`, `file_path`, `old_path`,
   `new_path`, `args`, `slug`, `conflict_path`, `node_uri` or `score`, and on any result
   string starting `kay://`.
2. **Snapshot + budget** (`tests/contracts/test_mcp_tool_list.py`): exactly the eight names;
   compact-JSON `list_tools()` equals the committed snapshot and is ≤ 12,288 bytes; no tool
   publishes an `outputSchema`; every tool has the four annotations with the D6 values.
3. **Import-linter** (`pyproject.toml`): one `forbidden` contract, sources = every non-`core`
   package, forbidden = `core.frontmatter_io`, `core.document`, `core.file_pattern`, ignore list
   limited to `a2kay.services.files.*`. Today's non-`files` importers, and where they go:
   `services/feedback_store.py` (writes through `services.files.documents`),
   `services/validation.py` (baseline seeding asks the file storage for unparseable files),
   `routers/meta.py` (the context-overlay write is deleted with `intro_regen`),
   `services/entity_store_memory.py` (holds fields, not `Document`).
4. **Names resolve** (extends main's dotted-name test): every backticked or `name(`-shaped
   identifier in the tool descriptions, the instructions text, `user.fix`, `map.routes[].call`
   and every catalogue `hint` names a live MCP tool, a parameter of one, or a registered kind
   or field.
5. **Routes run** (`tests/contracts/test_intro_routes.py`): on the cold-vault fixture, every
   rendered `map.routes[].call` is executed through the MCP client and returns without error.

The question replay (`tests/contracts/test_questions.py`, cold-vault-benchmark) is the
sixth gate in practice: when this change lands, `_legacy.py` is deleted and every question
runs on the eight tools.

### D13 — Big-bang switch

No aliases. Before the switch the **owner** runs, by hand, a read-only grep of the vault's
`.a2kay/prompt.md`, `.a2kay/skills/`, `.a2kay/constitution.md` and any agent skill directories
for the old names (`entity_`, `graph_`, `meta_`, `search(`, `query(`, `move(`, `download`,
`fetch_resource`, `validate_vault`, `sync`, `file_path`, `frontmatter`, `node_uri`) and edits
what it finds. The implementing agent prints the command in the handover and never edits the
real vault (AGENTS.md §2).

### D14 — `find`: one door for search and query

`find` is the graph router's `query` verb with `mcp_name="find"`, grown by `text` and `facet`:

- **Filters** are main's `graph_query`: `type` (one kind or a list), `parent` (transitive
  unless `transitive=false`), `backlinks_of`, `outgoing_of`, `where` with operator suffixes
  (`=`, `!=`, `>=`, `>`, `<=`, `<`) and typed comparison, partial dates as spans, AND across
  keys. `edge` narrows `backlinks_of`/`outgoing_of` to one edge type (`find(backlinks_of=X,
  edge="owner")`); an unknown edge is an `invalid_filter` finding `undeclared_edge`. Cost: one
  optional string, 67 B of schema. `path` is no longer a structural key: a `where` or `order` on `path` or `uri` names an
  undeclared field and is refused. A `where` value `@<class>` on an enum field matches the
  values of that lifecycle class (D17).
- **Refusals** are main's, re-coded onto the catalogue: unknown kind `unknown_type`; every
  filter problem in one `invalid_filter` with `findings` (`undeclared_field`, `invalid_value`,
  `bad_operator`, `type_coerce`, `not_filterable`); bad order `bad_order`; another query's
  cursor `cursor_mismatch`; a foreign cursor `invalid_argument(cursor)`. No sentence anywhere
  in this change lets an unknown field return an empty page.
- **Order**: `when`, `created`, `updated`, `id`, `title`, `type` or a scalar field in scope,
  `-` for descending; default by `ref`. Keyset on `(sort value, ref)`, missing values last.
  With `text` and no `order`: tier order (D10).
- **`total`** always: all matching rows without `text`; `name` + `text` rows with it.
- **`facet`** (one field name, or `type`): `facets = {field, values}` — up to 20
  `{value, count}` over the whole match set, count descending, a link value as its ref.
  Accepted (review §6, 10 §7.3): it is the generic answer to "how many by X" and keeps SQL off
  the table. Cost: one string property, ~120 B of schema; one GROUP BY branch in the query
  builder. A field that is not filterable is `invalid_argument(facet)` with `allowed`.
- **`summary`** on rows: a kind may declare `summary: [field, …]` (≤ 4 top-level scalar or
  single-link fields, validated at load). A row of that kind carries one string,
  `"status=active · horizon=bounded · part_of=project/12"`, defaults applied, empty values
  left out, built from the index without opening a file; absent when the kind declares none.
  One string, not a dict, so page-tsv keeps encoding rows as TSV (05 §4.3). A caller-chosen
  `fields=[…]` projection is not added.
- **Cursor**: query-bound `k2.` as main, the fingerprint now covering `text` and `facet`. A
  text page resumes by offset into the tiered order; a vault change between pages may shift
  rows (accepted: no `stale_cursor` code).

### D15 — `create` deduplicates a retried call

LLM clients retry after a timeout and do not resend a request id, so the server dedupes
without client cooperation (07 §4.3, review W1):

- `create_fp = sha256(type, parent ref, canonical fields minus server-owned keys, normalized
  body, sha256 of any attached bytes)`, stored as a graph node column (derived, rebuilt from
  the vault).
- A `create` whose fingerprint equals that of an entity of the same type created within the
  last 15 minutes writes nothing and returns that entity: `{ref, version, changed: false,
  warnings: ["deduplicated: …"]}`. No file, commit or event.
- A `create` with an explicit `id` that exists and has the same fingerprint is the same no-op;
  different content is `id_exists` as before.
- The window, not forever: an identical capture an hour later is a deliberate repeat.
- No `request_id` parameter on MCP.

### D16 — Similarity stays, off the agent wire

The evidence job ranks claims by any-word keyword similarity and reads a numeric score.
The search router's `search` verb stays on the spoke and the CLI (`a2kay search search`)
with `kinds`, `mode` (`hybrid|lex`) and `score`, one hit per entity named by `ref` instead of
`node_uri`/`file`/`line`. It leaves MCP. Agents get `find`, which has no score and no mode.
`mode="lex"` keeps its meaning for the job: any-word keyword rank, no embedding model.

### D17 — Lifecycle classes on enum fields

An enum field may group its values: `classes: {live: [...], open: [...], done: [...]}`
(every value in at most one class; names free, `live` and `open` conventional). `map.kinds[].live`
counts the `live` class; `find(where={"status": "@open"})` matches the class's values; an
unknown class is an `invalid_value` finding with `allowed`. Accepted by Alex (§6.9): "what
is live" and "the inbox" become one call without guessing enum values. The bundled kinds
declare classes where they have a status enum; the owner's vault copies are the owner's edit.

### D18 — No output schemas on the tool list

Decided on bead a2kay-p9q's numbers: output schemas are 57 % of `list_tools()` (13.4 KB of
23.4 KB at bc1e6b4); without them twelve tools are 9.8 KB, so eight tools with `find`'s
merged input fit 12 KB with room. MCP makes `outputSchema` optional; results still carry
`structuredContent`, the typed models stay the contract in code (same model on every
surface, D3), and the snapshot and question tests pin the shapes. Rejected: trimming
descriptions (what review W2 complained about) and one-line schemas (`{"type":"object"}` buys
nothing a client can use). Fallback, if a client is found that refuses `structuredContent`
without a schema: one-line schemas, which cost ~40 B per tool. Implementation verifies in
Claude Code first (Alex §6.10).

### D19 — `read` returns one `links` list and its `ancestors` (bead a2kay-8cb)

The web UI's entity page needed 16–28 calls (bead a2kay-8cb; its draft
`entity-read-relations` is superseded by this decision). Folded into `read` at near-zero cost:

- **`links`** replaces `backlinks` + `outgoing`: rows `{ref, title, edge, dir}`, `dir` `in|out`,
  `edge` the edge type. No `type` (the ref's prefix) and no origin (storage). Authored links
  only; `contained_in` and inline-item edges are never rows. Distinct on `(ref, edge, dir)`;
  ordered link fields before `mention`, `out` before `in`, then edge, then ref; capped at 20, so
  mentions go first. A `mention` row carries `text`, the wikilink's body source (`x|alias`), so
  a client maps each body link to its row or renders a broken-link chip; a waiting target is
  `{ref: null, title: <text as written>}`, as links-as-values reads it. When anything is left
  out, `link_counts` keyed `<dir>:<type>:<edge>` holds the honest totals, children included.
  It reuses main's `_links` dedupe, cap and counts (read-size-and-defaults); titles come from
  the graph nodes in the same query, no read per row.
- **`ancestors`** replaces `parent`: `[{ref, title}]` root first, the parent last. One
  spelling for the parent; the breadcrumb costs no walk.
- **`fields`** stay effective values with `meta.defaulted`; the draft's values-as-written view
  is not added (one spelling per value).

Measured on the cold-vault fixture (bc1e6b4, a projection of today's read into the new shape):

| entity | links part before → after | whole read before → after |
| --- | --- | --- |
| `project/55` (90K body, 1 incoming mention) | 75 → 152 B | 3,145 → 3,222 B |
| a call with 5 participants and 2 body mentions (one waiting) | 175 → 589 B | 861 → 1,275 B |
| `register_item/36` (2 ancestors, 1 link) | 73 → 149 B | 586 → 662 B |

About 80 B per row against ~13 B per bare ref: the titles and edge names an agent fetched with a
read per link before. Tool list: ~0 (no new `read` parameter; `find` gains `edge`, 67 B).

## Risks / Trade-offs

- **Earlier deltas on the same requirements.** `server-owned-history`,
  `attachments-behind-a-blob-store`, `entity-is-fields-and-meta` and `error-catalogue` modify
  some of the same requirements; tasks 0.1a–0.1j name each one. Before archiving, rebase every
  MODIFIED block on the then-current main specs (`openspec validate --strict` fails on a
  missing header, not on stale prose).
- **`ref` replacing `type`+`id`** breaks every existing client call → accepted under D13.
- **Name addressing can surprise**: `read("85")` may answer with whichever single kind has id
  85 → only on exactly one match; several give `ambiguous_ref` with candidates, and the result
  always names the canonical ref.
- **One row per entity** hides a second relevant chunk → `hits` counts them; `read` returns
  the body; `section` reads the part.
- **No output schema** may degrade a client that renders results from it → D18 fallback.
- **Dedupe merges a deliberate identical create inside 15 minutes** → rare; the warning says
  so and names the original.
- **Spoke ceiling differs from MCP ceiling** for `attachment` → same model, different bound;
  stated in the spec.
