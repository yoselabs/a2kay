# Web UI backend needs, refreshed against main (2026-11-08)

Audit of `backend-needs.md` (2026-10-05) against main after mcp-wire-v2 (8 tools). Read-only audit: no code
changed, live vault and live MCP never touched. Evidence: code, ADRs 0057/0060/0068/0070/0071/0074/0077,
`tests/routers/discovery/test_ui_needs.py` (10 tests, all pass today), `tests/usecases/**`, beads (`bd` works, not locked).
Key: Y = met, P = partly, N = missing. Test file below = `tests/routers/discovery/test_ui_needs.py` (UN).

## A. The 2026-10-05 needs

| need | st | evidence / what is missing |
|---|---|---|
| Titles on every ref | Y | `RefTitle`, `LinkRow`, `Neighbour`, `EntityRow`, `LinkRead` all carry `title` (`wire/models.py:160,191,219,411,572`). Change-feed rows: no feed (see Live) |
| Effective fields + which are defaulted | P | `read.fields` is effective (`entity_view.py:96`) but `effective_fields()` returns the defaulted list and `entity_view` throws it away (`_`). Smallest fix: `EntityRead.defaulted: [names]` |
| Field definitions via intro | P | `intro(kind=K, purpose="write")` returns `KindField` with enum, list, set, default, one_of, inherited_from, nested `fields` (`models.py:1226`, UN 7.4). Default `purpose="read"` returns only filters/relationships, no field defs (`discovery.read_structure`, ADR 0068): a UI must pass `purpose="write"`. Missing on `KindField`: field `sensitivity`, `unique`, a link target spelled as data (it is inside `type` text), widget hints. Write purpose carries global rules, `complete=false` + `next_call` when they are not all sent: UI must ignore |
| Links `{ref,title,edge,dir}` authored, deduped | Y | `link_rows` `entity_view.py:261`; containment and inline items excluded; rows distinct on (ref, edge, dir) |
| Body wikilink -> ref + title / unresolved | P | Mention rows carry `text` = link as written (`LinkRow.text`, `entity_view.py:318-330`), unresolved rows have `ref` null and `title` = text. But rows share the 20-row cap, so on a hub body some `[[x]]` have no row. Fix: mention rows for links actually in the body are exempt from the cap, or `read` returns resolved spans |
| Typed before mentions, counts when cut | Y | `_row_order` sorts mention last; each (edge,dir) keeps `GROUP_SHARE=2` then fill (`entity_view.py:45-49,299-315`); `link_counts` keyed `dir:type:edge` |
| Ancestors root-first with titles | Y | `EntityRead.ancestors: [RefTitle]` with `children` (UN 7.2) |
| Full body on demand | Y | `read(ref, section="*")` = whole entity, whole body (`entity_view.py:83,152`). Plain cap is 12,000 B of the whole reply (`core/vault/sections.py:36`, spec read-fits-a-client D2, no ADR). Note `"*"` also flattens aspect fields and `extra` into `fields` |
| `version` for edit | Y | `meta.version`; a section read gives `~part` (not valid with whole `body`) |
| Totality (bad value comes back as value + finding) | P | Unresolved link is marked (above). No scenario shows a malformed field on read returning raw + finding; `validate_vault` is CLI-only (`graph.py`, `surfaces=_CLI`). Untested, treat as N |
| Roots | Y | `find(parent="/")`, `+type=` (UN 7.1) |
| Children with own child count | P | Full rows carry `children` (`retrieval.py:814,828`). Compact rows drop it, and `find(queries=…)` forces compact when `rows` is null (`find_batch.py:93`). Sidebar batch must send `rows:"full"` per query. Hint: lazy-expand arrow cost = full rows |
| Sort by title, page, total | Y | `order="title"`/`"-title"` (`query_filter.py:54,443`), `total`, `cursor` |
| One hit per entity, ref never null, snippet | Y | `EntityRow` + `passages[{section,text}]`, `related`; `type=[…]` list for the link picker |
| Title/alias prefix match | Y | `match:"name"` after exact (UN 7.5); code-under-name not a hit |
| Cold search time | P | Search no longer builds inside the verb: background warm-up (`services/search_warm.py`, ADR 0073) and name tier is lexical. Open: first find after idle 6.0 s (a2kay-6x01.60); two-or-more-word text embeds the query (one word, id, date, phrase do not). Cmd-K type-ahead needs a measured cold number: none recorded |
| `find(backlinks_of, edge)` + titles + page + total | Y | `graph.py` query; `edge` picks one link field (feature walk_what_surrounds_an_entity) |
| `find(type=T)` by title/updated, page, total | Y | `order` takes `title`, `created`, `updated`, `when`, any scalar field |
| `update` diff + `version`; link values as refs | Y | `entity.py:664`; `LinkResolver` resolves refs before store |
| Conflict carries current in read shape | Y | `current_view` `entity_view.py:348` = `entity_view(section="*")` dumped (UN: "conflict carrying read model") |
| Defaulted field saved unchanged stays defaulted | Y | `core/writes/write_plan.py:71` drops default-equal fields |
| Per-field validation findings on update | Y | `validation_failed` `details.findings[{check, field, reason}]` (`typed_errors.py:124`), ADR 0072: block or counted work-down |
| Create with parent | Y | `create(parent=…)`; `update(parent=…)` moves |
| Tag values in use + counts | P | `find(type=T, counts=["tags"])` -> `counts[{field, values[{value,count,title}], truncated}]` (renamed from `facet`, a2kay-z1u2; `backend-needs.md` still says `facet=`). Capped at 20 values (`retrieval.py:93 _FACET_VALUES`), no prefix param: chip suggest sees only top 20. Fix: `counts_limit`/prefix or raise cap |
| Change feed `changes(after=cursor)` | N | No verb. `ChangeEventBus` is in-process, sync, no persistence, consumed by the job scheduler only (`core/events.py`, `jobs/scheduler.py:289`). Ontology router never calls `publish_change` (`routers/ontology.py`); watcher only reloads ontology (`watcher.py:214`). Event has no title and no cursor. Bead **a2kay-6mm** (open, P2). Stopgap: `find(order="-updated", where={"updated>=": T})` sees creates/updates, not deletes, moves, or kinds |
| Ontology type events | N | same bead a2kay-6mm |
| Principal `ui` | P | `audit_middleware.py:96-124`: only an MCP client named `a2kay-ui`. An in-process call (no MCP ctx) is principal `cli`, which sees everything (`call_context.py:64`) and skips consent. UN 7.8 pins the MCP path only |
| Audit volume per page | N | No sampling or skip. Every invocation emits a row (`audit_middleware.py:242-256`); `read(refs=[n])` nests `self.read` so it emits n+1 `entity.read` rows. Fine for 2 calls/page, wrong for a 3 s poll. No bead |
| Renderer hook `_meta["a2kay/html"]` | P | `RenderMiddleware(renderer)` (`mcp/server.py:93`): `renderer(tool_name, structured_content) -> str|None`, runs only on success, writes to `result.meta`, never content (UN 7.7). `serve.py:292` never passes a renderer, so nothing renders today; no config or plugin point registers one. Needs: a registration site (serve/app), and the `_meta.ui` resource wiring from spike/apps-idiom. No bead found |
| Page-call budget (1-2) | P | Entity page = `read(ref)` + `find(queries=[children, backlinks per edge, …])` = 2, `intro(kind=)` once per kind (cache). Sidebar auto-expand = 1 `find(queries≤10)` with `rows:"full"`. `read(refs≤20)` batches. Within budget if the cap and compact caveats above are handled. Server time 50 ms: unmeasured |

## B. New since 2026-10-05

| topic | state for a UI |
|---|---|
| Sensitivity (ADR 0077) | Vault setting, default **off**: nothing withheld, no marks on the wire, `sensitive` arg absent from schemas. UI must work in both modes; read `sensitivity` marks only when present. **On**: private entity in `find` = stub row `{ref,title,match:"name",sensitivity:"private",withheld:true}`, `read` -> `private_withheld`; restricted is never named or counted. Fields above level -> `withheld_fields`; link/ancestor stubs show ref only. Opt-in is `sensitive={level,reason}` (a2kay-wl94.25 will make it a plain value). Private opt-in is self-consent (`consent.py:55`): a "Reveal" button can send it. **Restricted needs owner elicitation** (`consent.py:84`, `ctx.elicit`): a browser MCP client has no elicitation, so `consent_unavailable`. In-process `cli` principal bypasses it all. Decide: UI never reveals restricted, or the owner-in-browser counts as the owner |
| conversation / task / action_item | `action_item` rows are derived from `## Action items` lines (ADR 0075): no file, `find(type="action_item", where={"conversation":…})` lists them with `derived_from`, `fields owed_by/status/due` (feature see_pending_action_items). Editing = `update(ref=conversation, edits=[…])` on the body line; no per-line verb. Review per line is bead **a2kay-ww3h.3** (open). `task` is an ordinary leaf kind, editable like any entity. `ref` of a derived row is not shown to be readable; read-only page should link to `derived_from` |
| Aspects / plugins | Plain read hides aspect fields and names them in `meta.aspects`; `read(aspect=name)` or `section="*"` returns them; `intro(kind=)` lists `KindAspect` fields. Page = extra read per aspect, or `"*"` and split client-side. Uninstalled plugin fields are in `omitted_fields` |
| Handles ("ADR 0007") | `read` accepts a handle; `EntityRead.handle`/`EntityRow.handle` formatted (`models.py:526`). Y |
| `meta.effective_trust` | `"low"` only, only on claim-citing kinds (`entity_view.py:128`, `EntityMeta`). Y: render a badge |
| History / versions | N for MCP. `history_status/push/sync` are CLI-only (`admin.py:206-254`); git is not an agent tool (ADR 0040); no per-entity history read, no old-version read. `meta.created/updated` only |
| `kay://entity/{type}/{id}` resource | `mcp/resources.py`: read-shape via `entity_view`, a possible no-tool first paint path |

## C. Gaps

| gap | UI view | smallest backend change | bead? |
|---|---|---|---|
| No change feed, no ontology events | live update, sidebar | `changes(after=cursor)` over a persisted event log; ontology router publishes | a2kay-6mm (open) |
| Renderer never registered in serve | MCP App first paint | `serve.py` accepts a renderer/`a2kay-ui` plugin point; `_meta.ui` resource | none |
| `defaulted` list not on read | properties panel | `EntityRead.defaulted` from `effective_fields()` second value | none |
| Mention rows cut by 20-row cap | entity body | exempt body-wikilink mention rows, or return resolved spans | none |
| Compact rows lack `children`; `queries` forces compact | sidebar | allow `children` in compact, or default `rows` per query | none |
| Facet values capped at 20, no prefix | edit form chips | `counts` limit or prefix arg | none |
| Field defs only under `purpose="write"`, no sensitivity/unique/link target data | edit form widgets | add `rows`-style `purpose="fields"` or put them on read purpose; add `link_target` | none (ADR 0068 split) |
| In-process UI is principal `cli` (sees all, no consent) | every view, sensitivity-on | route in-process UI via the MCP path as `a2kay-ui`, or a `ui` principal in `resolve_call` when no ctx | none |
| Restricted entity cannot be approved from a browser | withheld stub, reveal | owner-approval flow in UI (not elicitation), or never reveal | none (ADR 0077 history) |
| Audit row per nested ref, no skip for `ui` reads | polling, all views | audit `ui` reads sampled, or one row per outer call | none |
| No per-entity history / old versions | history panel | read-only `history(ref)` verb over git log | none |
| No per-line action-item verbs; derived rows not readable | task/conversation view | review verbs | a2kay-ww3h.3 (open) |
| Cold/first search time unmeasured for type-ahead | Cmd-K | record a cold number; keep-warm tail | a2kay-6x01.60, 6x01.56 (open) |
| Malformed field value on read not shown as value + finding | entity page | add `findings` to read when fields fail the schema | none |
| `backend-needs.md` stale (`facet=`, 24K cap, "answered" notes) | doc | edit the doc | a2kay-2lx covers committing the research |

## D. Five biggest blockers for a read-only entity page + sidebar + search

1. Renderer or in-process UI wiring: nothing calls `fastmcp_server_from_components(renderer=…)` and in-process calls run as `cli` (no `ui` principal, full visibility). The UI has no honest entry point yet.
2. Body wikilinks beyond the 20-row link cap have no resolved title (hub entities show unresolved chips).
3. Sidebar cost: compact rows have no `children`, and `queries` defaults to compact; needs `rows:"full"` or a backend change, plus a measured 50 ms budget.
4. Sensitivity-on behaviour: withheld stubs are renderable, restricted cannot be approved in a browser, `cli` bypasses everything. Needs a decision before any private vault is served.
5. Search type-ahead: cold and post-idle find times (6 s) unmeasured against Cmd-K; 2+ word text embeds the query.

Not blockers for read-only: change feed (poll `find(order="-updated")` meanwhile), history, per-line action items, tag suggest cap.
