# Web UI — what it needs from the backend read/write surface

Input for the mcp-wire-v2 owner, 2026-10-05. **Needs and reasons, not a design.** The backend
session owns the shape; where this file names a field or a parameter it is an illustration of the
need, not a spec. Evidence: `prototype/web-ui` (throwaway reader on a fictional vault),
`docs/design/web-ui/README.md`, `docs/research/kb-navigation-ux.md`, `design-c-ontology-driven.md`.

## How the UI reads

- The UI calls verbs in-process (browser) or as MCP tools (MCP App) — the **same verbs agents use**.
  No private UI data path: if the UI needs it, an agent gets it too, in the same shape.
- Python renders HTML from the verb results. Every page view is one call context, principal `ui`.
- **Budget: a page is 1–2 verb calls, server time ≤ 50 ms on a 5k-entity vault.** Today an entity
  page is 16–28 calls (prototype), mostly N+1 title lookups and edge-name/title joins done by hand.
- Live update: the page polls a change feed every ~3 s and re-reads what changed.

## The one principle that removes most calls

**Every reference the server returns carries its title** (and its type, by ref prefix or field).
In `links`, `ancestors`, children, search hits, `find` rows, link-typed field values, change-feed
rows. A bare ref forces a second read per ref; that is the N+1 the prototype measured.

## Read patterns, by view

### 1. Entity page — target: one `read` (+ one `find(parent=)` for children)

| need | why / how the UI uses it |
|---|---|
| typed field values, effective (defaults applied) + which ones are defaulted | properties panel; a defaulted value renders greyed so the user knows it is not written |
| the type's field definitions (kind, enum values, link target type, list/required, `one_of`, nested/inline items, inherited fields) | picks a widget per field for read **and** edit. Design C found `routers/ontology._describe` drops nested fields, `one_of` and `inherited` — the UI needs the full definition, from a describe verb or alongside `read` |
| links `{ref, title, edge, dir}`, authored only, deduped | Relations section grouped by `edge`, both directions. `edge == "mention"` → the weaker Mentions tier. `origin` and per-row `type` are **not** needed |
| **body wikilink resolution: link as written → ref + title, or unresolved** | the body renders each `[[x]]` / `[[x\|alias]]` as a titled link or a broken-link chip. `links` gives targets but not which written link maps to which target. Without it the UI must call the resolver itself (the prototype reached into `graph.resolve` on the store, which breaks the verbs-only rule). Either mention rows carry the written key, or `read` returns the body's link spans resolved — owner's choice |
| cap that does not let mentions crowd out typed relations | on a hub entity 20 mentions can hide every typed relation. Ranking typed edges first, or capping per `(dir, edge)`, both work; counts per `(dir, edge)` when cut |
| `ancestors` root-first with titles | breadcrumbs, and the sidebar auto-expands to the current entity |
| the full body on demand | the read-size body cap (24K → lead + outline) is right for agents; a page shows the whole body. The UI will ask for it explicitly (e.g. `section="*"`); it must not be a second code path |
| `version` | carried into the edit form for optimistic concurrency |
| totality | a malformed field value comes back as a value (raw + a finding), never an error; an unresolved link comes back marked unresolved with its written key, not dropped |

### 2. Sidebar tree (Notion-like drill-down over `contained_in`)

| need | why |
|---|---|
| roots: entities with no parent, per type | top level of the tree. Design A found `graph.query` cannot list entities with no parent today |
| children of X with `{ref, title, type}` + **each child's own child count** | lazy expand: the arrow only shows when count > 0, without a call per child |
| sort by title, page/limit + total | stable order; containers with hundreds of children |

### 3. Search / Cmd-K

| need | why |
|---|---|
| one hit per entity: `{ref, title, type, snippet}`, ref never null | today hits are chunks with null `node_uri` and no title; the client dedupes and looks titles up |
| filter by type(s) | type facets; also the **link picker** in the edit form (owner field → only `person`) |
| title/alias prefix match that answers in tens of ms, cold | the palette searches as you type. First search today takes 12–40 s cold even in lex mode (`docs/design/web-ui/search-cold-start.md`, fix task exists) |

### 4. "Show all" for one relation, and type lists

| need | why |
|---|---|
| `find(backlinks_of=X, edge=E)` / `outgoing_of` with an edge filter, titled rows, paging, total | "47 projects have Robin as owner — show all". The prototype found `query(backlinks_of=)` cannot filter by edge, so sub-projects and mere mentions mixed |
| `find(type=T)` sorted by title or `updated`, paging, total | per-type list pages (the Notion "database" view, read-only first) |

### 5. Editing (entities, not files)

| need | why |
|---|---|
| `update` with only the changed fields + body + `version` | the form sends a diff; the server writes storage. YAML, paths, line endings never reach the browser |
| link field values accepted as refs | the picker returns a ref; the server stores it in its own spelling |
| conflict returns the current state in the **same shape as `read`** (effective fields, links, version) | the form re-renders "theirs vs mine" without another call (read-size already returns effective fields in `version_conflict.current`) |
| a defaulted field saved unchanged stays defaulted | read-size notes `update` drops a field equal to its default; the form must not turn every default into a written value |
| validation findings returned per field | inline error under the widget (enum value not allowed, required missing) |
| create with a parent | "new child here" in the tree |
| values already used for a field, with counts (e.g. all `tags` in use on `project`) | tag/chip inputs suggest existing values so the vault does not grow `ml`, `ML`, `machine-learning` side by side. Added 2026-10-05 after the owner chose the form editor. **Answered, on main (mcp-wire-v2):** `find(type=T, facet="F")` → `facets {field, values: [{value, count}]}` over the whole match set; each list element counts; case variants stay separate. Filter by prefix client-side; ask for a server prefix if values pass a few hundred |

### 6. Live updates

| need | why |
|---|---|
| a change feed: `changes(after=cursor)` → `[{ref, title, kind: created\|updated\|moved\|deleted}]` + new cursor | poll every 3 s; re-read only if the open page or an expanded tree node is affected |
| **ontology type writes appear in it** | today a type register/update publishes no `ChangeEvent`, so a new type would not appear in the sidebar |
| cheap when nothing changed | most polls return empty |

### 7. Later views — needs to keep in mind, not build now

- **Journal by day:** `find` sorted by a date field, with a date range.
- **Inbox:** captures and asks filtered by state.
- **Recents:** by `updated` desc (read-size's `memory.recent` ordering is the same need).
- **Review queues:** "field missing", "older than N days", "status = X" — absence and range filters.
- **Local graph:** neighbourhood to depth 2 with titles and edges, capped.

## Cross-cutting

- **Audit volume:** one page = one or two audit rows under principal `ui`. Whether UI reads are
  audited, sampled or skipped is the backend's call; today an un-entered read is recorded as `cli`.
- **Same shapes in-process and over the spoke** (AGENTS.md §2: two backends, one surface, same types).
- **MCP App first paint:** a model-visible read tool may carry pre-rendered HTML in result
  `_meta["a2kay/html"]` (never `structuredContent`, which replaces `content` in the model's view —
  measured in Claude Code; `spike/apps-idiom`). The backend only needs to allow a renderer hook to add
  `_meta`; the HTML itself is the UI's job.
