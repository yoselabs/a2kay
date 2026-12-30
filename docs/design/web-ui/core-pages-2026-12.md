# a2kay web UI: core pages design (Overview, Entity, Work)

Mockups live in `core-pages-mockups/` beside this file: `overview.html`, `entity.html`, `work.html` (light by default, `?dark` in the URL or the theme button for dark; tokens copied from `frontend/src/index.css`).

Data in the mockups is fictional; kinds are `kind-a`..`kind-h`. Every mockup ends with a dashed "design notes" strip showing the four states (loading, empty, error, refused/withheld) with the real components. Contrast: `contrast.py` over the real tokens, 0 fails (ink, soft, muted on bg/tile/well/sheet; acc links; on-acc; navy-ink; ok/warn/bad/idle shapes at 3:1; worst kind-stamp bucket at 4.5:1).

## 0. Rules for all three pages

**Derivation (ADR 0082, 0098 item 3).** One `ontology_ui` read (already `useOntologyUi`, 60 s stale) feeds every page. Nothing names a kind or a field. Hard-coded:

| allowed (page layout only) | never |
|---|---|
| the page's section order and grid; that Entity has a header, a body sheet, a link panel; that Work has an attention list above a board | a kind name, a field name (`status`, `due`, `tags`, `owner` are all read from the model) |
| the status-shape mapping, the stamp, relative-time formatting, the field-type renderers (string, link, datetime, enum, bool, object, many) | a column list, a card layout or a panel order per kind |

**Kind colour/letters:** `Stamp` and `KindPill` from `lib/kind.ts` only (hash bucket, name always printed beside it).

**Status by shape, with only what the model can say.** `Status` today has four fixed labels ("on track", "due soon", ...). The pages need it to take a *shape* (`ok` dot, `warn` half, `bad` diamond, `idle` ring) and a free label. Rule, all derivable:

| shape | when | source |
|---|---|---|
| ring (idle) | a value in a class that is not the queue's `waiting` class, or in no class | `fields[].classes`, `ui.queue.waiting` |
| dot (ok) | a value in the queue's `waiting` class (live) | same |
| half (warn) | the `ui.queue.due` field is within 2 days (or the kind's own `now` class is not used: pure date maths) | `queue.due` value |
| diamond (bad) | the `queue.due` field is in the past and the item is waiting | same |

Colour is never the only signal; text stays ink (palette rule).

**Links.** Every entity ref renders as `<a href="/ui/e/<kind>/<id>">` (router link, ADR 0089 shape). Titles come from the reply; a ref with no title shows the ref. A withheld stub (`sensitivity` set, no title) renders as a grey ring + "private", not a link.

**Text is text.** Titles, bodies, field values are React text nodes. The body goes through `markdown-it` tokens (or the shelf's markdown piece), mapped to React elements; no `dangerouslySetInnerHTML` (ADR 0103 item 6, kept by 0098).

**Refused states, all pages.** The client's `ApiError(code, message, hint)` is the one error type:

| code | UI |
|---|---|
| `vault_locked` | the same locked tile on every page ("The vault is locked by a merge conflict. Reads are refused until the owner resolves it and runs `a2kay sync`."), no retry button; health still renders |
| `not_found` | Entity page "No entity ... " tile with search suggestion (`did_you_mean` is on FindPage) |
| anything else | an error tile with the server's `message` and `hint`, a Retry button; the other blocks of the page are independent queries and keep working |
| sensitive | the UI reads at normal visibility (ADR 0103 item 7): private/restricted are never returned. Lists show `withheld` (a FindPage field) as "N private items not shown" in `muted`; an entity link to one is a stub |

**Loading.** Each block owns its skeleton (`.skel`), no page-level spinner; the page-in animation stays. No layout jump: skeletons are the final block height.

**Keyboard and focus (all pages).** Skip link first; `/` focuses the search box (the only global shortcut); `Esc` blurs it. Focus ring is the existing 2 px `--acc` outline. Tab order equals reading order. Lists and tables: rows are links, no custom roving index in v1 (Tab goes link to link), `j`/`k` is a later nicety. The kind stamp is `aria-hidden`; the pulse strip, the board lanes and the gloss are labelled landmarks (`aria-label`).

**Read-only (ADR 0103 item 3).** No drag handles, no `+`, no menus, no checkboxes, no status dropdowns, no hover raise on cards; cursor stays default except on links. Where something *looks* like it could be edited (board), it is built from the flat reading-sheet material (hairline, no clay shadow), not the raised clay material that means "pick me up".

## 1. Overview (home, `/ui/`)

**Purpose:** show the owner the shape of the vault, what moved lately and whether anything is broken, so they pick where to go next.

**Sections, in order**

1. **Problem banner** (only when something is not ok): one line, `s-warn`/`s-bad` shape, count and a link to the Problems block. Absent when healthy.
2. **Title + one-line state:** `<instance> · <N> entities in <K> kinds · last write <rel> · <M> things need your attention` (link to Work).
3. **Browse:** a grid of kind tiles.
4. **Last year:** the pulse strip.
5. **Recent** (wide) beside **Problems** (400 px column).
6. States specimen (design note, not part of the page).

**Blocks, verbs, fields**

| block | verb | fields read |
|---|---|---|
| title line | `admin_instance_info` | `instance`, `node_count`, `types` |
| "need attention" count | one `find` per kind with a `ui.queue` (`type`, `where`, `limit: 1`) | `total`; the sum. Batchable with `queries` |
| kind tiles | `ontology_ui` + `graph_activity` | `kinds[].name/group/shape/children`, `activity.kinds{kind: count}`; last-written day = the greatest key of `days` that holds the kind |
| pulse strip | `graph_activity` | `days{date: {kind: n}}`, 53 weeks x 7 |
| Recent | `graph_recent` (`limit: 10`) | `items[].ref/type/title/change/updated` |
| Problems: vault health | `admin_health` + `graph_validate_vault` + `graph_doctor` | `vault_writable`, `config_readable`, `graph_db_present`, `dot_a2kay_present`; `summary.broken_ref`; `schema_findings[]` count by `severity` |
| Problems: server | `admin_health.history`, `admin_history_status` | `state`, `tracked`, `remote`, `push_access`, `unpushed`, `alerts`, `conflicted`, `refused`, `last_error`, `synced_at` |
| Problems: pipeline | `admin_list_jobs`, `admin_job_status(name)`, `graph_pending`, `/healthz` | job `valid`, last run status/time; pending uri count; `search.coverage` |

**Layout from the ontology**

- Tiles are ordered by `group` (first-seen order from `ontology_ui`, alphabetical inside), then by count descending; the small line says `group · shape` (leaf/container). `ui.order` on a kind is not used here (it orders fields).
- A kind with 0 entities folds into one "N empty kinds" disclosure under the grid so a 25-kind ontology is not 25 tiles.
- `storage: inline` kinds (rows living inside another entity) are not browsable here: no tile.
- Pulse colour: a day takes the hue of the kind with the most writes that day (`k0..k7` bucket), `hi` when above the 90th percentile of the year. No kind named.

**Clicks**

| target | goes to |
|---|---|
| kind tile | the kind list page (see decision D1; default `/ui/k/<kind>`) |
| title-line attention link, banner link | `/ui/work`, anchor `#problems` on the page |
| Recent row title | `/ui/e/<kind>/<id>` |
| "All recent" | `/ui/recent`, a later list page (D1); until then the link is hidden, Recent shows 10 only |
| pulse square | focusable, tooltip with that day's per-kind counts; not a link in v1 (no verb filters Recent by day, see gaps) |
| Problems row | a finding count links to a findings list in a later ticket; in v1 the row expands inline to the first 10 findings (`check`, `reason`, `severity`, `type`) |

**States**

- Loading: tiles, strip, table, three problem tiles each skeleton separately.
- Empty vault (`node_count` 0): the tile grid and Recent are replaced by one empty tile "Nothing here yet. Entities appear as agents and jobs write them." The Problems block still shows.
- Error: per block ("Recent could not load", message, hint, Retry). A failing `graph_doctor` must not blank the page.
- Locked: the locked tile replaces everything but the Problems/server tile (health is allowed while locked).

**5 vs 50,000 entities**

| | 5 entities | 50,000 |
|---|---|---|
| tiles | 2 to 3 kinds with counts; empty kinds folded | all non-empty kinds; counts from `graph_activity` in one call, never one count per kind |
| pulse | a few lit squares; strip stays full width | `graph_activity.days` is bounded by 365 x kinds; computed once client side |
| Recent | 5 rows, no "All recent" | exactly 10 rows; server max is 200 (`graph_recent`), UI never asks more than 10 here |
| Problems | instant | `graph_doctor` lints every file on disk: O(vault). The page must not call it on load at scale: it reads a cheap digest (gap G1) and the full report only on demand |
| virtualisation | none | none on this page: every list is capped small by design |

**Delight:** the year pulse strip. Each day is a square in the hue of what was written that day; a glance tells which kinds you live in, and the strip is built from nothing but `graph_activity` and the kind-hash palette that already exists.

## 2. Entity (`/ui/e/<kind>/<id>`)

**Purpose:** show one entity as a reader would want it: who it is, its fields, its text with the people and things it mentions beside the paragraph, and everything it links to or is linked from, grouped by relation.

**Sections, in order**

1. Breadcrumb: `kind` / ancestors root-first / current.
2. **Header tile** (`.head`): left, stamp (lg), kind pill, `kind/id` in mono, a status chip; the title (serif 42); a summary line. Right, the field panel (`dl.spec`).
3. **Body** sheet: the Markdown body, one paragraph per row, a margin column (`.gloss`, the G mockup's p2) listing the entities that paragraph mentions.
4. **Links** (out) and **Linked from** (in), two columns, grouped by relation.
5. **Contains** (only for a `container` shape): a 37 px table of the children.
6. Footer line: created, updated, version, attachments.
7. States specimen.

**Blocks, verbs, fields**

| block | verb | fields read |
|---|---|---|
| breadcrumb | `entity_read` | `ancestors[]` (`ref`, `title`) root first, then the entity |
| header | `entity_read` | `ref`, `title`, `handle`, `meta.effective_trust` (a `trust: low` chip), sensitivity field |
| field panel | `entity_read` + `ontology_ui` | `fields{}` and the kind's `fields[]` for type/enum/classes/link_to/many/format |
| summary line | `entity_read` + kind `summary` | the `summary` field names, read from `fields` and joined with ` · ` |
| body | `entity_read` | `body`, `meta.truncated` |
| margin glosses | `entity_read.links[]` | rows with `edge: "mention"`: `text` (the wikilink source as written), `ref`, `title`, `dir`; matched to the body's own `[[...]]` tokens by `text` |
| Links (out) | `entity_read` | link-typed `fields` (`{ref, title}`) grouped by field name; plus `links[]` with `dir: "out"` and `edge` = a field name |
| Linked from | `find(backlinks_of=ref, type=<incoming.kind>, edge=<incoming.field>, limit=5)` per entry of the kind's `incoming[]`; `mention` tier from `find(backlinks_of=ref, edge="mention")` | `items[].ref/title/summary`, `total`, `next_cursor` |
| Contains | `find(parent=ref, order="-when", limit=20)` | `items[]`, `total`, `counts` by `type` |
| footer | `entity_read` | `meta.created/updated/version/attachments[]` |

`entity_read.links` is capped at 20 with `link_counts` (`in:<kind>:<edge>`) and `links_cut`; the page never relies on it for completeness. It uses it only for the margin and for the first rows; the "All N" link is the paged `find`.

**Layout from the ontology**

| part | rule |
|---|---|
| field panel | fields in the kind's `ui.order`, then declaration order; skip `ui.hide`; skip the title field, link fields that are `many` and long (they get their own Links group), and empty values; `ui.together` groups (e.g. a start, end, duration) become one row `a to b (c)`; `format: duration` formats seconds; a `datetime` shows relative text with the absolute value in `title`; an `enum` with `classes` is a status shape; a `many string` is `#tag` chips; an `object` is a "N items" disclosure; `sensitivity` is a lock chip |
| status chip in the header | the first enum field with `classes` (or `ui.queue.status`), absent if none |
| summary line | the kind's `summary` list, in order |
| Links (out) groups | one group per link field that has a value, heading = field name, sub = `link_to` kinds; a final "mentions" group (the `mention` edge) |
| Linked from groups | one group per `incoming[]` entry (`kind` via `field`), ordered by `ui.order` panels if given, else by the newest `when` first (ADR 0082 item 3); each shows 3 to 5 rows, its total, and "All N"; a last "mentioned by" group is the weaker tier |
| Contains | only for `shape: container`; rows grouped by `type`, columns are the child kinds' common ones: Title, Kind, Summary (the child kind's `summary` fields), Written |
| order of panels | page layout is fixed; inside Links/Linked from, `ui.order` may reorder panel names |

**Body and margin (G mockup, `p2` classes).** The Markdown is split into block tokens; each block renders as `.par` (62 ch text column + a flexible margin column). For each `[[ref|alias]]` token in the block, the margin shows one row: kind stamp (sm), title (link), and a small label. Label comes from the `LinkRow`: the field name when the link is also a field value ("owner"), else "mentioned". A mention whose `ref` is null is unresolved: shown as the written text with a `s-bad` shape, "link waits for its target". The same ref twice in a block is one row. In the text column the wikilink is a normal link with the alias. A paragraph with no links has an empty margin (no placeholder). Below a width where the margin cannot fit, the glosses stack under the paragraph (the narrow layout comes later).

**Clicks**

| target | goes to |
|---|---|
| any ref link | `/ui/e/<kind>/<id>` |
| breadcrumb kind | the kind list (D1); ancestors to their pages |
| "All N" | an inline expansion of that group (paged 20) in v1, no new route |
| attachment name | download via `entity_attachment` (`format: link`) in a later ticket; v1 shows the name only |

**States**

- Loading: header skeleton then body skeleton; the field panel and Links load from the same `entity_read`, the Linked-from groups load separately and each shows its own skeleton.
- Body cut: `meta.truncated` true: a note "Showing the lead and outline" with "Read all" (needs gap G3). Outline is shown as a short list of section titles.
- No body: "No body. This entity has fields and links but no text." (the sheet is not drawn).
- Not found: tile with the ref and a search link.
- Withheld/sensitive: if the verb returns a stub (`sensitivity`, no title/fields), the page shows kind stamp, ref, and "Private entity, withheld. The UI reads at normal visibility." No fields, no body.
- Locked: the locked tile.
- Error: the header tile is replaced by an error tile; Links/Linked from each fail alone.

**5 vs 50,000**

| | 5 | 50,000 |
|---|---|---|
| body | any | the server cuts the body at its read cap (24K characters: lead + outline); the page asks for the whole body explicitly (G3) |
| Links out | complete | `entity_read.links` max 20, then "All N" via `find` |
| Linked from | complete | a hub (a person linked from 4,000 tasks): 3 to 5 rows per group plus the exact `total`, "All N" pages 20 at a time; groups sorted by recency so a hub still shows something current |
| Contains | complete | first 20 by recency with `total`; "All N" pages. Large containers are not virtualised on this page (the kind list is) |
| virtualisation | none | none on this page; only the kind list page needs it (37 px fixed rows) |

**Delight:** the margin. The body reads like an annotated letter: every person, project and decision a paragraph names sits right beside it, with its kind stamp, so you never leave the text to know who "Robin" is.

## 3. Work (`/ui/work`)

**Purpose:** show everything waiting on the owner (the attention list) and the state of tasks as columns (the board), read-only, on one page.

**Sections, in order**

1. Title + one line: "Read only. Nothing here can be dragged or filed; changes come from agents and the CLI."
2. Count tiles: N need attention (navy), N overdue, N live on the board.
3. **Needs attention:** one sheet table, grouped by queue.
4. **Board:** kind switcher (only when more than one kind has a board), then the lanes.
5. States specimen.

Order reason: the attention list is where the owner acts (outside the UI); the board is context. Both are visible without a tab switch (the owner asked for them merged).

**Blocks, verbs, fields**

| block | verb | fields read |
|---|---|---|
| queues | `ontology_ui` | every `kind` with `ui.queue`: `{status, waiting}` or `{empty}`, optional `owner`, `due` |
| attention rows | one `find` per queue kind: `where: {<queue.status>: "@<queue.waiting>"}` or `where: {<queue.empty>: null}`; `order: "-when"` (see G4); `limit: 20`, `fields: [owner, due, status, ...summary]` | `items[].ref/title/when/<fields>`, `total`, `next_cursor` |
| source column | the row's link fields that point to a kind with a different shape (e.g. `sources`) | first link `{ref, title}` |
| count tiles | the same `find`s | `total`s; overdue computed client side from `queue.due` |
| board kinds | `ontology_ui` | kinds with `ui.options.board` (the field name, an enum) |
| board columns | `ontology_ui` | that field's `enum` (order = column order), `classes` |
| column totals | `find(type=kind, counts=[board_field], limit=1)` | `counts[].values[value, count]` |
| cards | one `find(type=kind, where={board_field: value}, order="-when", limit=20, fields=<summary>)` per column; batched | `items[]`, `next_cursor`, `total` |

**Layout from the ontology**

- **Attention rows:** columns Title, State, Owner, Due, Source. State: the board/queue status value with the shape rule in section 0. Owner = the `queue.owner` field value (free text is shown as is; no "you" claim, see D3). Due = the `queue.due` field, absolute short date; empty if none. Grouping: one group per queue kind, group header = kind name plus a small derived description ("status is live", "answer is empty"); inside a group, soonest due first, undated last (needs G4); a group with no items is not drawn. A queue of `empty` form has no Due; its State column is how long it has waited (from `when`).
- **Board:** columns are the enum values in the kind's declared order. A value in a class that is not the queue's `waiting` class folds into a narrow collapsed lane (count + latest few). Classes decide only fold vs open and the top rule colour (live lanes navy, folded lanes hairline); no class is named in code (the code compares to `ui.queue.waiting`; a kind with a board but no queue treats the first class listed as open and the rest as folded; D4).
- **Card fields:** title (link) and a meta line made from the kind's `summary` fields (value, then shape for the due field), plus the first non-`many` link field that has a value, shown by its title (never chosen by kind). Today a task shows: due (shape), urgency, firmness, assignee. Fields of type `many`, `object`, `inline` never appear on a card.
- **Why it cannot look editable:** lanes are open columns with a 3 px top rule and no filled "well" (the `col` well is a pressed slot, which reads as a drop target); cards are the flat sheet material with the hairline `--paper` shadow, not the raised clay card; no grip, no `+`, no lane menu, no counts as buttons, no checkbox, state is text beside a shape, not a select. The only controls are links, the kind switcher (a `seg`) and "Show all/More". A one-line "Read only" statement sits under the title.
- **Shared selection (delight, below):** focusing or hovering a card highlights the same entity's row in the attention list and vice versa (matching `ref`).

**Clicks**

| target | goes to |
|---|---|
| a title (row or card) | `/ui/e/<kind>/<id>` |
| Source link | the source entity |
| "Show all N" under attention | expands the table inline, paged 20 (`next_cursor`) |
| "Show all N" / "More" under a lane | loads the next 20 cards in that lane |
| kind switcher | swaps the board (the attention list is unchanged) |
| count tiles | scroll to Needs attention / Board |

**States**

- Loading: the table and each lane skeleton separately.
- Nothing waits: "You are clear. No queue holds an item." Board still shows.
- No board kind: "No kind has a board. A kind gets one when its ontology sets `ui.options.board`." No lanes drawn.
- No queue kind: the attention section shows "No kind declares a queue."
- Error: per section and per queue; one failing queue shows its own error row inside the table, the other groups remain.
- Locked: the locked tile. Withheld: `withheld` count shown under the table, "N private items not shown".

**5 vs 50,000**

| | 5 tasks | 50,000 |
|---|---|---|
| attention | all rows, no "Show all" | the first 20 per queue; `total` exact; "Show all" pages |
| board | every card visible, lanes of different height | exact column totals from `counts` in one call; 20 cards per column (server default `limit` is 20 without `text`); done/dropped lanes folded to 2 cards with their totals ("2 latest of 612"); never loads a whole column |
| virtualisation | none | none: bounded by the 20-per-page rule; a column that a user pages through grows by 20 each time and stays small in practice. A virtualiser is needed only on kind lists |
| overdue tile | 0 | computed from the loaded page only: label it "overdue (of those shown)" unless the server counts (G4) |

**Delight:** the two halves are one view. Focus a card and its row lights up in the attention list (or the reverse), so "what needs me" and "where it sits in the flow" read as one picture, without a single write control.

## 4. Verbs the pages need that are missing or return too little

(ADR 0103: a gap is a verb ticket ahead of its view.)

| id | gap | needed by | proposal |
|---|---|---|---|
| G1 | **No cheap Problems digest.** `graph_doctor` lints every file on disk; `graph_validate_vault` walks the vault; fine at 5 entities, O(vault) at 50,000 | Overview Problems | a read verb `admin_problems` (api only) returning counts by severity, broken refs count, job states, pending count, embedding coverage, each with a `checked_at`; computed in the background and cached, so the page reads one cheap reply. The full lists stay on `graph_doctor` |
| G2 | **`/healthz` `search.coverage` is not in `contract/openapi.json`** (only `/v1/*`), so the typed client cannot read it | Overview Problems (pipeline) | add `/healthz` to the contract (or fold coverage into G1) |
| G3 | **Whole body.** `entity_read` cuts the body at its read cap and sets `meta.truncated`; there is an `outline`/`section` mode but no "full body" for the UI | Entity | `entity_read(full=true)` on the api surface only (agents keep the budgeted read) |
| G4 | **Order and counts for queues.** `find.order` documents only `-when` (newest first). Attention wants soonest due first with undated last, and an exact overdue count | Work | `find.order` accepting `when` ascending with nulls last (or a field name); an `overdue`/before-date facet via `where: {"due<": today}` with `counts` (the `where` comparators exist for dates, verify nulls) |
| G5 | **Recent by day.** `graph_recent` has `type` and `limit` only | Overview pulse (clickable days), "All recent" | `since`/`until` (or `on`) filter and `next_cursor` use (the page type already has `next_cursor`) |
| G6 | **Per-kind "last written"** only derivable to day precision from `graph_activity` | Overview tiles | acceptable at day precision ("today", "3 days ago"); no ticket unless the owner wants minutes |
| G7 | **Who "me" is.** A queue's `owner` field (`owed_by`) is free text; nothing tells the UI which value is the owner | Work ("waiting on you") | none for v1: the UI shows an Owner column and says "need your attention" of the whole queue (D3). If wanted: `intro(view=user)` name matched, or a vault setting |
| G8 | **Entity read of a withheld ref.** `RefTitle` has a stub form (`sensitivity`, no title); `entity_read` of a private ref is unspecified in the contract | Entity | pin it by a contract sample: return the stub, never a 404 that leaks nothing but also never fields |
| G9 | **Kind list page verb needs.** `find(type=K, order, limit, cursor)` exists; the list needs a sort by any `summary`/`time` field, not only `-when` | Kind list (D1) | same as G4 |
| G10 | **Count of queue items across kinds in one call** | Overview "need attention" | not needed: N `find`s (N = kinds with a queue, usually 2) batched with `queries`; no verb |

Verified as sufficient: `ontology_ui` (fields, classes, enum, `link_to`, `incoming`, `summary`, `time`, `ui.order/hide/together/options/queue`, `children`, `shape`), `graph_activity`, `graph_recent`, `find` (`where`, `@class`, `counts`, `fields`, `parent`, `backlinks_of`, `edge`, `cursor`, `total`, `withheld`), `entity_read` (`links[].text` matching body wikilinks, `ancestors`, `link_counts`), `admin_health`, `admin_instance_info`, `admin_list_jobs`, `admin_job_status`, `graph_pending`, `graph_validate_vault`.

## 5. Tickets to cut

Dependencies use the existing tickets: lsdg.1 scaffold, lsdg.2 contract, lsdg.3 test harness (done); new ones are named here.

**Shared**

| title | one line | depends on |
|---|---|---|
| Page shell and error boundary | nav bar (Overview, Work, Palette, search box, theme), skip link, `/` shortcut, one `ApiError` view (locked, not found, generic) | lsdg.1 |
| Status takes a shape and a free label | extend `Status` to `{shape, label}`, palette entry, shape rule helper (`queue`, `classes`, `due`) with unit tests | lsdg.1 |
| Typed hooks for the read verbs | `useRecent`, `useActivity`, `useFind`, `useEntity`, `useHealth`, `useDoctor` etc. over `apiGet`, with valibot schemas from lsdg.2 | lsdg.2 |
| Relative time and field renderers | `datetime`, `enum+classes`, `many string`, `link`, `object`, `format: duration` renderers driven by a `UiField`; palette entries | lsdg.1 |
| Markdown body to React | markdown tokens to elements, no raw HTML, wikilink tokens exposed to the caller | lsdg.1 |

**Overview**

| title | one line | depends on |
|---|---|---|
| Verb: problems digest (G1) | cached `admin_problems` read verb on `api`, contract sample | none |
| Contract: `/healthz` coverage (G2) | include `/healthz` in OpenAPI or fold into G1; regenerate types | G1 |
| Overview: kind tiles | grouped tiles from `ontology_ui` + `graph_activity`, empty kinds folded; scenario | shared hooks |
| Overview: year pulse strip | 53 x 7 grid from `graph_activity.days`, hue by dominant kind, tooltip; scenario | kind tiles |
| Overview: recent table | 10 rows of `graph_recent`, 37 px rows, change shape; scenario | shared hooks |
| Overview: problems block | three tiles, inline findings, banner; reads G1 | G1, status shape |
| Verb: recent by day (G5) | `since`/`until` on `graph_recent`; then make pulse squares and "All recent" links | none |
| Kind list page (D1) | `/ui/k/<kind>`, `find` with cursor, fixed 37 px rows, virtualised | G4, shared hooks |

**Entity**

| title | one line | depends on |
|---|---|---|
| Verb: full body (G3) | `entity_read(full=true)` on `api` | none |
| Contract sample for a withheld ref (G8) | pin what `entity_read` returns for a private ref | none |
| Entity: header and field panel | derive rows from `ui.order/hide/together` and field types; scenario per rule | field renderers, status shape |
| Entity: body and margin | split body into paragraphs, match `[[...]]` to `links[].text`, margin rows, unresolved state | markdown, G3 |
| Entity: Links and Linked from | out groups by field; in groups from `incoming[]` via `find(backlinks_of, edge)`; "All N" paging | shared hooks |
| Entity: Contains | child table for containers via `find(parent)`; paging | shared hooks |
| Entity: states | loading, not found, withheld, body cut, locked | G8 |

**Work**

| title | one line | depends on |
|---|---|---|
| Verb: queue order and overdue count (G4) | ascending `when` with nulls last, overdue facet | none |
| Work: attention list | one `find` per declared queue, groups, shape rule, paging | G4, status shape |
| Work: board | kind switcher, columns from the enum, folded done-class lanes, per-column paging, exact totals | shared hooks |
| Work: flat card and lane components | the read-only look (hairline card, open lane) with a palette entry | lsdg.1 |
| Work: shared selection | card/row highlight by `ref` across both halves | attention list, board |
| Work: count tiles and states | counts, "clear", "no board kind", per-queue errors | attention list, board |

## 6. Decisions for the owner

| id | question | default |
|---|---|---|
| D1 | The Overview tile, the breadcrumb kind and "All recent" need a **kind list page** and a **recent list page**, which the ADR's three core pages do not include | add one small list page, `/ui/k/<kind>`, as the fourth route (a 37 px virtualised table, `find` with cursor); "All recent" waits for G5 and is hidden until then |
| D2 | Overview shows Problems always, or only when something is wrong | always, in the right column; the banner above the title appears only on a finding |
| D3 | "Waiting on you": the owner field is free text and the UI does not know who you are | say "need your attention" for the whole queue, show an Owner column, no "you" filter |
| D4 | A kind with `options.board` but no `queue` has no "waiting" class to decide which lanes open | open the first class listed, fold the rest; if the ontology wants better, add a `ui.options.open` hint |
| D5 | Search: a results page or a dropdown | v1 dropdown under the nav box (top 8 from `search_search`, Enter opens the first); a results page later |
| D6 | The pulse strip is not asked for in ADR 0103 | keep it; it costs one call already needed and shows the vault's shape. Drop it if the owner calls it decoration |
