# Research — navigating and reviewing a typed knowledge base (UX patterns → a2kay IA)

2026-10-04. Scope: how typed/relational note tools let people move through and review a
knowledge base, and what information architecture a2kay's web UI should take. Read with
`web-ui-stack.md` (stack: server-rendered HTML + htmx, palette, graph lib) and
`mcp-apps-as-web-ui.md` (MCP Apps shell); this doc owns the IA, not the stack.

**Sources checked 2026-10-04.** Every URL and product claim below was re-checked against the
live vendor page. What changed:
- URLs: Obsidian moved to `obsidian.md/help/...`, Tana to `outliner.tana.inc/learn/...`;
  generic hubs (Confluence, Capacities, Anytype, Logseq, Reflect, Mem, Roam) replaced by the
  specific pages; new sources [24]-[40].
- Anytype "sets" are now **Queries**; sidebar = pins/favorites (as widgets) + Recently Edited +
  Types; graph is global only; backlinks are a header property, not a bottom section.
- Notion breadcrumbs struck (not in help); verified pages are Business/Enterprise only.
- Confluence stale review = Content manager "Last active" filter (Premium/Enterprise) + status
  lozenge, not "last-updated"; Confluence databases have two-way entry links.
- Mem "related notes while writing" → Heads Up panel / Similar Mems; Reflect AI is optional,
  bring-your-own API key; Tana "AI commands bound to a supertag" → AI autofill on supertags.
- Capacities added where it fits (backlinks + unlinked mentions, queries, local graph only,
  stacked side panel, hover preview). Roam has **no primary source** reachable (app-only help);
  Roam claims kept but marked third-party.

---

## 1. Pattern × tool matrix

| Pattern | Who does it best | How |
|---|---|---|
| Sidebar = typed sections | Notion [1], Capacities [27], Anytype [33] | Notion: Favorites / Teamspaces / Shared / Private, each a nested page tree. Capacities: every object type listed, plus user Sections. Anytype: Shared Pins / My Favorites (each a link or live widget, e.g. a pinned Query), Recently Edited, Types (objects grouped by type). |
| Sidebar = containment tree | Confluence [7] | Space sidebar holds the content tree; spaces don't nest, pages nest without limit. |
| Breadcrumbs | Confluence [24] | Path of parents at top of every page; click to climb. (Notion removed: not supported by [1]; help documents only a `/bread` block.) |
| Entity page anatomy | Notion [2], Capacities [28], Anytype [34], Tana [12] | Typed properties above the body; body is free prose. Anytype shows properties in the header under the title. Tana supertags add template fields to the node; pinned fields stay on top. |
| Relations as table columns | Notion [2], Confluence [25] | Notion: two-way relation property; rollup aggregates across related rows (count, latest date, % checked). Confluence databases: Entry link + Entry backlink fields; "Entry link details" is a lookup, not an aggregate. |
| Relations as sections | Obsidian [8], Capacities [29], Tana [26], Roam [10]* | Linked references at page bottom (Roam: grouped by source page). Anytype is the exception: Backlinks is a header property [35]. |
| Linked/filtered views | Notion [3], Obsidian Bases [9], Tana search nodes [13], Anytype queries [36], Capacities queries [30] | A saved query rendered as table/board/calendar, embeddable in a page. Tana search node = live query by supertag + field. Anytype Queries (formerly "sets") embed as Inline Views. |
| Backlinks vs relations | Obsidian [8], Capacities [29], Logseq [18], Roam [10]* | Linked (explicit link) vs **unlinked** (name appears in text, not linked) mentions — one click turns unlinked into linked. |
| Graph | Obsidian [11], Anytype [37], Logseq [18], Capacities [31] | Obsidian: global graph + **local graph** (depth N) with filters/groups. Anytype: global graph, filter by type, toggle link vs property edges. Capacities: local graph only. Mostly a curiosity; local graph is the useful one. |
| Search / palette | Notion [4], Obsidian [19], Tana [12], Reflect [21], Capacities [32] | Notion Cmd-P/Cmd-K search with filters; Obsidian Cmd-P palette + Cmd-O quick switcher; Tana/Reflect/Capacities Cmd-K. |
| Daily / journal | Logseq [18], Reflect [21], Obsidian [20], Tana [12], Roam [10]* | Journal stream is the home page; today on top, scroll back through days; anything linked from a day shows in that page's references. Tana adds week/month/year nodes. |
| Inbox / triage | Tana [12], Notion [5], Mem [23] | Tana sidebar Inbox for quick capture to classify later; Notion inbox = notifications; Mem opt-in Inbox (2020, pre-2.0). Capacities has no general inbox. |
| Spaced review | Logseq [18] | `#card` blocks reviewed on an SRS schedule; Obsidian only via community plugin [38]. |
| Stale-entity review | Notion wikis [6], Confluence [39] | Notion **verified pages** carry an owner and an expiry; on expiry they show as unverified (Business/Enterprise only). Confluence content manager filters by "Last active" (Premium/Enterprise) + content status lozenge; no verify-with-expiry. |
| Peek / hover preview | Notion [2], Obsidian [17], Capacities [31], Confluence [40] | Notion side/center peek of a DB row. Obsidian page preview on Cmd-hover. Capacities hover previews. Confluence Smart Link side panel. |
| Split panes / sidebar stack | Obsidian [19], Tana [26], Capacities [31], Heptabase [22], Roam [10]* | Obsidian tabs/splits/stacked tabs. Tana panels open right. Capacities side panel, up to 3 stacked. Heptabase right sidebar; card Info lists whiteboards holding it. Roam shift-click to right sidebar. Notion has peek only, no general split. |
| Spatial maps | Heptabase [22] | Cards placed on whiteboards; one card on many boards; sub-whiteboards nest. |
| Recents / favorites | Notion [1], Obsidian bookmarks [19], Anytype [33] | Per-user state, separate from the content tree. Obsidian has no core recents pane (quick switcher only). |
| Keyboard-first | Obsidian [19], Notion [4], Tana [12] | Back/forward, open-in-split, palette for every command. |
| AI over notes | Mem [23], Reflect [21], Tana [12], Capacities [32] | Mem: chat/agent over notes, Heads Up panel + Similar Mems surface related notes. Reflect: optional AI (own API key), AI search + similar notes. Tana and Capacities: AI autofills supertag/object properties. Anytype: no built-in AI, official MCP server. |

\* Roam: no primary source reachable (help lives inside the app); claim from third-party descriptions only.

Takeaways that matter for a2kay:
- **Three distinct link strengths exist in the best tools:** hierarchy (Confluence tree),
  typed relation (Notion relation), loose reference (Roam linked/unlinked). Most tools
  have two. a2kay has all three in its schema already (§2).
- **Pages are property-block + body + references** almost everywhere (Anytype puts backlinks
  in the header instead). Nobody puts relations only inline in prose.
- **Saved queries beat the graph** for real work: Notion linked views, Bases, Tana search
  nodes, Anytype and Capacities queries. The global graph is low-value; the local graph earns a small slot.
- **Review is the weakest area across all of them**: verification expiry (Notion, paid
  tiers), SRS cards (Logseq) and a "Last active" stale filter (Confluence, paid tiers) are the
  only first-class review flows; Anytype's docs suggest a hand-built "triage, oldest first"
  query. None knows what kind of thing it is reviewing. This is a2kay's opening.

---

## 2. a2kay's link model → UI surfaces

From `docs/glossary.md` and the ontology YAML (wireframes assume the **k pack**: adds
`company`, inline `employment`, numeric `{id:03}` folders):

| a2kay mechanism | Example | UI surface |
|---|---|---|
| containment (`children:` → `contained_in` edge) | project → decision/claim/signal/option/question/probe/artifact; research → also register, journal; register → register_item | sidebar tree, breadcrumbs, "Contents" tabs grouped by child type |
| link field (`link[kind]`, edge named after the field) | claim.evidence, decision.based_on, probe.tests, question.positions, signal.attributed_to | typed **Relations** sections on the page, both directions, labeled by field name ("evidence →", "← based_on") |
| inline kind | person.employment → company | rendered as a table inside the owner's property block |
| mention (`[[x]]` in body) | any prose | **Mentions** panel, below relations, visibly the weaker tier |
| ask (core kind) | system → owner question | inbox lane, not search |
| capture (`Inbox/`) | dropped file, dictated idea | inbox lane until absorbed/parked/dropped |

This is richer than Roam/Obsidian (only mention) and Notion (relation, no prose-mention
tier). The UI should show the tiers, not flatten them into one "backlinks" list.

---

## 3. Shell wireframe (v1)

```
+----------------------------------------------------------------------------+
| a2kay  [ Cmd-K  search or jump...                          ]   Inbox 4  ?  |
+------------------+---------------------------------------------------------+
| INBOX        (4) | Projects / 136-Acme migration / claims / 0042           |
|  captures    3   |                                                         |
|  asks        1   |                (entity page, see 4)                     |
| PROJECTS         |                                                         |
|  > 136 Acme mig. |                                                         |
|    decisions 7   |                                                         |
|    claims   12   |                                                         |
|    signals  31   |                                                         |
|    questions 2   |                                                         |
|  > 141 Home      |                                                         |
| RESEARCH         |                                                         |
| PEOPLE           |                                                         |
| COMPANIES        |                                                         |
| SOURCES          |                                                         |
| JOURNAL (later)  |                                                         |
| -- by type --    |                                                         |
|  claim  signal   |                                                         |
|  option question |                                                         |
+------------------+---------------------------------------------------------+
```

- Top block: containers (project, research, person, company) as a tree, children grouped
  by type with counts — the Confluence tree, but typed (Capacities-style per-type groups).
- Bottom block: flat per-type lists for root-level kinds (`Claims/`, `Questions/`,
  `Sources/`, `Docs/`), each a filtered `graph.query`.
- Breadcrumbs from `contained_in` chain.

## 4. Entity page wireframe (v1, a claim)

```
+--------------------------------------------------------------------------+
| claim/42  Clients lack an audit trail for vendor changes                 |
| [open]   in Projects/136 Acme migration   updated 2026-09-30   [edit]    |
+--------------------------------------------------------------------------+
| PROPERTIES                                                               |
|  status     open                     expires   2027-01-01                |
|  about      [project/136]                                                |
|  depends_on [claim/17 Vendors change weekly]                             |
+--------------------------------------------------------------------------+
| BODY (markdown; ## Claim / Reasoning / Falsifier / Cheapest test / Trail)|
|  ...                                                                     |
+--------------------------------------------------------------------------+
| RELATIONS                                     out ->     <- in           |
|  evidence ->         signal/88 CTO said "no log"   measured   2026-09-12 |
|                      call/2026-09-12 kickoff       documented            |
|  counter_evidence -> source/301 Vendor docs        reported              |
|  <- based_on         decision/0007 Build audit log first                 |
|  <- tests            probe/9 Interview 5 clients   [running]             |
|  <- positions        question/4 Is audit the wedge? [tension]            |
+--------------------------------------------------------------------------+
| MENTIONS (prose [[...]], weaker)        3 notes                           |
|  journal/2026-09-14  "...[[claim/42]] came up again with..."             |
+--------------------------------------------------------------------------+
```

- Properties: link fields render as chips (title, not id); enums as badges.
- Relations: one row group per `edge_type`, outgoing then incoming, each row hydrated with
  title + status/strength — the Notion relation column turned sideways.
- Mentions: Roam linked references, grouped by source, snippet around the link.
- Peek (later): click a chip with modifier → right-pane preview, Notion-peek / Roam sidebar.

## 5. Views and phasing

| Phase | View | Built on | Pattern borrowed |
|---|---|---|---|
| v1 | Entity page | `entity.read` + `graph.backlinks` + `graph.query` | Notion page + Roam references |
| v1 | Search / Cmd-K | `search` (hybrid, `kinds` filter) | Notion quick find, Obsidian switcher |
| v1 | Sidebar drill-down | `graph.query(parent=, type=)`, `graph.contains` | Confluence tree + Capacities type groups |
| v1 | Type list | `graph.query(type=, where=)` | Notion database table (read-only) |
| later | Inbox | `graph.query(type=capture, where={status:new})` + asks | Tana inbox |
| later | Journal by day | `graph.query(type=journal)` | Logseq/Roam journal stream |
| later | Local graph | `graph.walk(steps=1..2)` | Obsidian local graph |
| later | Review queues | see §7 | Notion verification, Logseq SRS |
| later | Split pane / peek | client-side, any read | Roam sidebar, Notion peek |

## 6. Verbs a2kay does not have (checked `src/a2kay/routers/`)

- **Typed, titled neighbourhood.** `entity.read` returns `backlinks`/`outgoing` as bare
  URIs; `graph.backlinks` adds `edge_type`/`origin` but no title; `graph.query` has titles
  but no `edge_type`. The Relations section needs one call returning
  `(direction, edge_type, origin, uri, type, title, status)`. Today: three calls + join.
- **Sort and range on `graph.query`.** `where` is exact-match AND only
  (`graph_store.query_nodes`), order is fixed `ORDER BY n.uri`. Blocks: journal newest-first,
  "recently updated", stale review (`expires < today`, `updated < 90d ago`), date ranges.
- **Absence filter.** Open asks = "no `answer`"; `where` cannot express a missing field.
  `services/asks.open_asks` does it internally; no verb exposes it.
- **Counts / rollups.** No aggregate (children per type, evidence per claim). Sidebar
  counts and Notion-style rollups need `graph.count(parent=, group_by=type)` or similar.
- **Peek / summary read.** `entity.read` is the whole body; a hover card wants title +
  key fields + first paragraph.
- **Hydrated walk.** `graph.walk` returns URIs only; the graph view needs type + title.
- **Unlinked mentions.** No verb finds prose that names an entity (title/alias) without
  `[[...]]`. Resolution keys (`node_keys`) already exist to build it.
- **Recents / favorites.** No per-user UI state anywhere. Either browser-local or a small
  UI-state store; it is not vault data.
- **Triage actions.** Absorbing a capture is an `entity.update` (`status`, `absorbed_into`)
  plus maybe an `entity.create` — workable, but a one-call `capture.absorb` would make the
  inbox button atomic.
- Not a blocker: `backlinks`/`walk`/`edges` are spoke/CLI-gated, but the UI calls routers
  in-process (`web-ui-stack.md` §1), so gating does not apply.

## 7. Five ideas a typed KB with an LLM server can do that Obsidian can't

1. **Evidence ledger on every claim.** Claim page sorts `evidence` / `counter_evidence`
   by the target's `strength` enum (felt < asserted < reported < documented < measured)
   and date; status is derived, never typed. The LLM proposes the status change
   ("3 measured supports, 0 counter → supported?") as an `ask`. Obsidian has untyped links.
2. **Type-aware review queues.** One queue per rule the ontology implies: claims past
   `expires`; claims `open` with no evidence; probes `running` without a `result`;
   questions `open` with no `answered_by` older than N days; signals `live` but superseded
   in prose; decisions whose `revisit_trigger` text an LLM judges now met. Each row has a
   one-click fix. Needs §6 sort/range/absence.
3. **"What this needs to advance" panel.** `conditions:` in the ontology
   (`require`, `require_section: Outcomes`, `disallow`) render as a checklist on the page:
   a probe shows "write ## Outcomes before running", an option shows "refused needs a
   revisit_trigger". Generated from the schema, not hand-written.
4. **Tension view.** A `question` with `kind: tension` and two `positions` renders
   the two claims side by side with their evidence ledgers; claims with `contradicts`
   edges feed it automatically. The LLM drafts "what would settle it" and proposes a `probe`.
5. **Assisted triage.** Inbox row for a `capture` shows the LLM's proposed kind, parent
   and link fields (backed by `search` + `broken_refs.suggested_targets`); accept = absorb
   into a typed entity with `absorbed_into` set. Plus a schema-review lane from
   `graph.mention_clusters`: "people keep writing `[[company]]` in signals — add a field?"

---

## Sources (checked live 2026-10-04)

1. Notion — Navigate with the sidebar: https://www.notion.com/help/navigate-with-the-sidebar
2. Notion — Relations & rollups: https://www.notion.com/help/relations-and-rollups
3. Notion — Linked databases: https://www.notion.com/help/guides/using-linked-databases
4. Notion — Keyboard shortcuts / Search: https://www.notion.com/help/keyboard-shortcuts , https://www.notion.com/help/search
5. Notion — Updates and notifications (Inbox): https://www.notion.com/help/updates-and-notifications
6. Notion — Wikis and verified pages: https://www.notion.com/help/wikis-and-verified-pages
7. Confluence Cloud — Navigate spaces: https://support.atlassian.com/confluence-cloud/docs/navigate-spaces/
8. Obsidian — Backlinks: https://obsidian.md/help/plugins/backlinks
9. Obsidian — Bases: https://obsidian.md/help/bases
10. Roam Research — no public primary docs (in-app help only): https://roamresearch.com/
11. Obsidian — Graph view: https://obsidian.md/help/plugins/graph
12. Tana — Learn (supertags, command line, sidebar, daily notes): https://outliner.tana.inc/learn
13. Tana — Search nodes: https://outliner.tana.inc/learn/features/search-nodes
14. Capacities — Object types: https://docs.capacities.io/reference/content-types
15. Obsidian — Properties: https://obsidian.md/help/properties
16. Anytype — Docs hub: https://doc.anytype.io/anytype
17. Obsidian — Page preview: https://obsidian.md/help/plugins/page-preview
18. Logseq — Docs: https://docs.logseq.com/ ; DB version tags: https://github.com/logseq/docs/blob/master/db-version.md#tags
19. Obsidian — Command palette / Quick switcher / Bookmarks / Tabs: https://obsidian.md/help/plugins/command-palette , https://obsidian.md/help/plugins/quick-switcher , https://obsidian.md/help/plugins/bookmarks , https://obsidian.md/help/tabs
20. Obsidian — Daily notes: https://obsidian.md/help/plugins/daily-notes
21. Reflect — https://reflect.academy/how-to-use-reflect , https://reflect.academy/keyboard-shortcuts , https://reflect.academy/using-backlinks-and-tags , https://reflect.app/blog/ai-search
22. Heptabase — https://wiki.heptabase.com/fundamental-elements , https://wiki.heptabase.com/user-interface-logic , https://wiki.heptabase.com/newsletters/2025-09-12
23. Mem — https://help.mem.ai/features/heads-up , https://help.mem.ai/features/collections , https://get.mem.ai/blog/introducing-mem-2-0 , https://newsletter.mem.ai/p/new-in-mem-timeline-mem-it-clipper
24. Confluence — View a page (breadcrumbs): https://support.atlassian.com/confluence-cloud/docs/view-a-page/
25. Confluence — Database fields: https://support.atlassian.com/confluence-cloud/docs/database-fields/
26. Tana — Navigation (references, panels): https://outliner.tana.inc/docs/navigation
27. Capacities — User interface: https://docs.capacities.io/reference/user-interface
28. Capacities — Object properties: https://docs.capacities.io/reference/object-properties
29. Capacities — Backlinks: https://docs.capacities.io/reference/backlinks
30. Capacities — Queries: https://docs.capacities.io/reference/queries
31. Capacities — Navigation / graph: https://docs.capacities.io/reference/navigation , https://docs.capacities.io/faq/editing/full-graph-view
32. Capacities — Shortcuts / AI: https://docs.capacities.io/reference/shortcuts , https://docs.capacities.io/reference/ai-assistant
33. Anytype — Sidebar sections / widgets: https://doc.anytype.io/anytype/basics/sidebar/sections , https://doc.anytype.io/anytype/basics/sidebar/widgets
34. Anytype — Properties: https://doc.anytype.io/anytype/organize/properties
35. Anytype — Links (backlinks): https://doc.anytype.io/anytype/create/links
36. Anytype — Queries / Inline views: https://doc.anytype.io/anytype/organize/queries , https://doc.anytype.io/anytype/features/inline-queries
37. Anytype — Graph: https://doc.anytype.io/anytype/features/graph
38. Obsidian — Spaced repetition (community plugin): https://community.obsidian.md/plugins/obsidian-spaced-repetition
39. Confluence — Manage your content tree (content manager): https://support.atlassian.com/confluence-cloud/docs/manage-your-content-tree/
40. Confluence — View content in a side panel: https://support.atlassian.com/confluence-cloud/docs/view-content-in-a-side-panel/
