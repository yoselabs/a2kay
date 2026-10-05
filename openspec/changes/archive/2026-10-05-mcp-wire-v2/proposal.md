## Why

The agent that uses a2kay over MCP should see entities, fields, links and kinds, and should
answer an everyday question in one call. Today it sees the storage and a surface built for
the schema: 12 tools named `<router>_<verb>`, 23.4 KB of tool list in every agent context
(57 % of it output schemas, `meta_intro` alone 6.3 KB), `path`, `frontmatter`,
`file`/`line`, `node_uri`, `slug`, `args`, `old_path`/`new_path` in arguments and results,
two doors for one question (`search` and `graph_query`), `move` beside `update`, a resource
that returns the raw file, and instructions that tell the agent to "learn its ID and path
conventions". The 2026-10-04 agent review (`docs/research/mcp-feedback/README.md`) found
this change itself stale: ten tools in its design against eight in its decision, and a
pinned rule that an unknown filter field returns an empty page. The engine half of that review shipped additively on
today's tools (order, operators, `total`, query-bound cursor, tiered entity search, read
budget, owner status). This change is the one breaking switch: it puts the domain model on
the wire, merges the doors, and lands last in the binding chain.

## What Changes

- **BREAKING** The MCP tool set becomes eight prefix-free tools: `intro`, `find`, `read`,
  `create`, `update`, `delete`, `attachment`, `feedback` (Alex, 2026-10-01). `sync` is
  already deleted by `server-owned-history`; `validate_vault` stays a CLI operator report;
  `download` and `fetch_resource` merge into `attachment`; `move` merges into
  `update(parent=…)`.
- **BREAKING** `find` = `search` + `query`: one call with `text?` and every filter main's
  `graph_query` has — `type`, `parent`, `backlinks_of`, `outgoing_of`, `where` with operator
  suffixes and partial dates, `order` (`-when` …), `total`, the query-bound cursor — plus
  main's text tiers (`match` `name|text|related`, `hits`, one row per entity). `score` and
  `mode` leave the wire. `facet` counts rows by one field. Rows carry a kind-declared
  `summary` string.
- An unknown kind, field, enum value, operator, order, section or intro section is refused
  with the valid set, as main already does for most of them; no sentence in this change
  lets an unknown filter field return an empty page.
- **BREAKING** `type/id` is the address every result returns. An addressing argument also
  accepts a name (id, title, alias) when exactly one entity answers to it, else
  `ambiguous_ref` with candidates. `kay://` stays internal and in resource URIs only.
- **BREAKING** One response model per verb, on every surface. No `path`, `frontmatter`,
  `file`, `file_path`, `slug`, `args`, `conflict_path`, `old_path`/`new_path`, `node_uri` or
  `score` in any MCP argument or result. `read(ref, section?)` returns `{ref, type, id,
  title, ancestors, fields, body, meta, outline?, links, link_counts?}`.
- `read` folds bead a2kay-8cb: one `links` list (`{ref, title, edge, dir}`, `text` on mentions,
  waiting targets as `ref: null`, capped at 20 with honest `link_counts`) instead of `backlinks`
  + `outgoing`, and `ancestors` (root first) instead of `parent`. `find` gains `edge` to page
  one edge type of a link walk.
- **BREAKING** `update` takes `fields`, `unset` and `parent`; `create` takes `fields` (no
  `slug`, `frontmatter` or `args`); a local file is attached with one `attach` object.
- `create` deduplicates: the same content within 15 minutes returns the first entity with a
  `deduplicated` warning, so a retry after a timeout no longer makes a twin.
- `intro`: `user` as main has it (`fix` names `create`); a deterministic `map` (counts per
  kind, `live`, recent by domain time, question→call `routes` that a contract test runs);
  the menu joined to counts; `intro(kind=…)` returns one kind's structure, which a write
  refused for its fields also carries; unknown `sections` are refused; `kay://intro` mirrors
  it as a resource. `memory`, `stats.per_type`, `where_to_look` and per-kind locations go.
  The `intro_regen` job and its context overlay are retired.
- The connect-time instructions carry an owner line from the profile kernel and stop
  teaching path conventions.
- An enum field may declare lifecycle classes (`live`, `open`, `done`); `find` filters by
  `@class`, `map` counts `live`.
- No tool publishes an output schema; that pays for `find` inside the 12 KB budget.
- For the web UI's needs, also useful to agents (`docs/research/mcp-feedback/ui-needs-response.md`,
  "Added to mcp-wire-v2 now"): `find(parent="/")` lists the roots; `find`, `ancestors` and `links`
  rows carry `children` when above zero; `order` takes `title`; `intro(kind=…)` returns every
  part of every field's declaration and `ontology describe` drops nothing; the `name` tier also
  matches a title or alias prefix of three characters or more, after exact names; an optional
  renderer may add `_meta["a2kay/html"]` to a result; a call from the UI is audited as `ui`.
  The change feed is a later change.
- Every MCP tool gets MCP annotations; the entity resource renders from the entity; operators
  get a CLI-only `a2kay admin locate <type/id>`.
- Five contract tests hold the line: a vocabulary scan, a `list_tools()` snapshot with the
  12 KB budget, an import-linter rule that only `a2kay.services.files` imports
  `core.frontmatter_io`, `core.document` and `core.file_pattern`, a names-resolve test over
  every agent-facing string, and a test that runs every `intro` route.
- Big-bang switch: no aliases for the old names. Before switching, the owner greps the vault's
  prompt, skills and constitution text for old tool names (a manual step).
- Sensitivity is not built (bead a2kay-4jm); this change adds no `sensitive` parameter.

## Agent questions

The everyday questions from the review (06 appendix e, 09 slice 1), the one call that answers
each after this change, and the benchmark case in `tests/contracts` that checks it. Cases are
in `tests/coldvault/questions.yml`; "no case yet" means task 6.3 adds one.

| question | the call | case |
| --- | --- | --- |
| Who is the owner? | none: the instructions' owner line; `intro().user` | no case yet |
| What is live now? | `find(type="project", where={"status": "@live"}, order="-when")` | no case yet |
| What is new lately? | `find(order="-when", limit=10)` | no case yet |
| Open R189 (an old code) | `read(ref="R189")` | q03_open_r189 |
| What is the household-move project? | `read(ref="project/55")` | q04_read_big_project |
| Status of that project | `read(ref="project/55", section="status")` | q04b_read_one_section |
| Claims about continuous integration | `find(text="continuous integration", type="claim")` | q05_claims_on_ci |
| What sits under research 126? | `find(parent="research/126")` | q06_children_of_r126 |
| Five oldest untriaged captures | `find(type="capture", where={"status": "new"}, order="when", limit=5)` | q09_untriaged_oldest_five |
| Calls with Robin Vale | `find(type="call", backlinks_of="person/23")` | q14_calls_with_robin |
| Calls mentioning Fabrikam | `find(text="Fabrikam", type="call")` | q17_calls_mentioning_fabrikam |
| Decisions about Z in July | `find(text="Z", type="decision", where={"when": "2026-07"})` | no case yet |
| Latest journal | `find(type="journal", order="-when", limit=1)` | no case yet |
| How many captures in each status? | `find(type="capture", facet="status")` | no case yet |
| What fields does a capture have? | `intro(kind="capture")` | no case yet |
| An entity's attachments | `read(ref=…)` → `meta.attachments` | no case yet |
| An entity page: what links here, with titles, and where it sits | `read(ref=…)` → `links`, `ancestors` | no case yet |
| Every owner of a person | `find(backlinks_of="person/23", edge="owner")` | no case yet |

Privacy probes: `p01_r189_collision` (`find(text="R189")`) depends on exact search, which
shipped. `p05`, `p06` and `p09` wait for `entity-sensitivity`; `p09`'s `include_sensitive`
is not a parameter of this change's `find`. `questions.yml` still spells q09 as
`status: new, order_by: date`; task 6.2 rewrites it to the call above when `_legacy.py` goes.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `mcp-surface`: the eight-tool set; prefix-free names; `type/id` results and name
  addressing; no storage vocabulary; size budget without output schemas; annotations;
  names resolve; `attach` replaces `file_path`.
- `fastmcp-native-composition`: tool names are derived per surface.
- `mcp-resources`: the entity resource renders from the entity; browse rows carry `ref`;
  `kay://intro`.
- `resource-retrieval`: `attachment` replaces `download` + `fetch_resource`; a link carries
  `ref` + `name`.
- `entity-attachments`: `attachment` replaces `download`; `attach` replaces `file_path`.
- `discovery-handshake`: intro sections (`map`, no `memory`/location), `intro(kind)`,
  refused sections, owner line in the instructions, `stats.unindexed_files`.
- `vault-search`: `find(text=…)` rows are entities without score or mode; `search` stays on
  the spoke and CLI.
- `entity-crud`: read/create/update/delete shapes; `links` and `ancestors` on read; `unset`; reparent by `update`; create
  dedupe; listing rows without `path`.
- `graph-index`: `find` filters, `edge`, order, facet and summary; `path` not structural; refusals
  on catalogue codes.
- `ontology-engine`: a kind may declare `summary`; an enum may declare lifecycle classes.
- `feedback-loop`: the tool is `feedback` and returns an id.
- `self-correcting-errors`: examples name `find` and `attachment`; field refusals carry the
  kind's structure.
- `layer-contract`: markdown, document and file-pattern modules have one importer outside
  `core`.
- `intro-regen`: retired.
- `distilled-overlay`: the context-overlay write is retired with it.
- `audit-log`: a call from the web UI's client is attributed to principal `ui`.

## Impact

- Code: `verb_derivation.py`, `mcp/server.py`, `mcp/resources.py`, `routers/entity.py`,
  `routers/graph.py`, `routers/meta.py`, `routers/search.py`, `routers/admin.py`,
  `wire/models.py`, `services/discovery.py`, `services/retrieval.py`,
  `services/query_filter.py`, `services/graph_store*.py` (`create_fp`, facet),
  `core/schema.py` (`summary`, `classes`), `services/feedback_store.py`, `app.py`,
  `serve.py`, `jobsdk/ctx.py`, the bundled jobs (`intro_regen` deleted), `pyproject.toml`.
- Tests: the surface-invariant, wire-param, same-host gate, resource, intro-budget and jobs
  loopback tests are rewritten; five contract tests added; `tests/contracts/_legacy.py`
  deleted and `questions.yml` moved to the final spelling.
- Size: `list_tools()` from 23.4 KB (12 tools, bc1e6b4) to ≤ 12 KB (8 tools).
- Consumers: every MCP client prompt, skill or constitution naming an old tool breaks. The
  owner's vault text is checked by hand before the switch.

## Order

Depends on `error-catalogue`; followed by nothing (last). Binding implement/archive order: 1 `server-owned-history` → 2 `attachments-behind-a-blob-store` → vault migration → 3 `entity-is-fields-and-meta` → 4 `links-as-values` → 5 `error-catalogue` → 6 `mcp-wire-v2`.
