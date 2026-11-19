# Web UI review: code and text (2026-11-12)

Scope: src/a2kay/ui/* (minus vendored markdown-it.js, generated tailwind.css), transport/owner_api.py, ui_static.py, `ontology_ui` verb (routers/ontology.py:203), tests/ui/*. No edits made.
Verified by running node on the pure modules where marked (V). Severity: H = breaks a real flow or lies to the owner, M = wrong in common cases, L = edge or polish.

## Part A. Correctness

| # | Sev | file:line | Scenario | Fix |
|---|---|---|---|---|
| A1 | H | app.js:980 | `refreshTriageCount()` runs at module load, in parallel with `loadModel()`. `queues(model)` is empty, so the sum is 0 and the badge is hidden. It only appears after the owner visits Home or Triage. | Call it inside `loadModel().then(...)`. |
| A2 | H | triage.js:62,70,76 (V) | An item with no `when` gets `days = NaN`. `NaN >= min` is false for every lane, so the card is in no lane while `counts.total` still counts it. The page shows tiles for N, lists fewer, and "longest wait" reads "NaN years". | `days = Number.isFinite(d) ? max(d,0) : 0`, or an "undated" lane. Add a test with no `when`. |
| A3 | H | app.js:760,713,565,334,379 | Every list is `limit: 200` with no "more". Showing the true total next to 200 rows lies. 10k notes of one kind: the page says "Note (10412)" and lists 200; the sidebar tree lists 200; the board drops the rest; queue history stops at 200. | Page by cursor or offset (Load more), or at minimum say "Showing 200 of N". Share one `LIMIT` and one pager. |
| A4 | M | app.js:331-336 | `originTitles` fetches up to 200 rows of each origin kind, one kind after another. With more than 200 origins, titles are missing and the card says the raw ref (`conversation/123`). N+1 serial awaits. | Ask by the refs needed (`where ref in`), or run in parallel. |
| A5 | M | app.js:952 | `decodeURIComponent` is outside the `try`. `#/e/100%` throws URIError inside the hashchange handler: unhandled rejection, the old page stays. Links are built unencoded (`#/e/${ref}`, app.js:34, markdown.js:71), so a ref with `%` or `?` breaks. | Encode each ref segment when linking and decode inside the `try`. |
| A6 | M | app.js:721-727 | `markHere` compares the `href` attribute with `location.hash`. Browsers percent-encode spaces and non-ASCII in the hash, so the highlight and the auto-open of the sidebar never fire for such refs. It also re-opens folders the owner collapsed on every navigation. | Compare decoded forms. Open ancestors only on first fill. |
| A7 | M | app.js:20-21 | `reply.json()` runs before `reply.ok`. A proxy 502, the 404 plain text of ui_static, or a non-JSON 500 gives a SyntaxError message ("Unexpected token N...") on the page. | Check `content-type`; on failure throw `${verb} failed (${status})`. |
| A8 | M | owner_api.py:55 | `await self._call(...)` is not wrapped. If it raises instead of returning `(failed, envelope)`, the client gets a bare 500 text (feeds A7). Every failure, even not found, is 400; an oversize body is 400, not 413. | Catch, reply a 500 JSON envelope. Map codes to statuses. |
| A9 | M | app.js:194 vs 166 | Graph panel: "2 hops" reloads and `controls.replaceChildren` makes all boxes checked, while `hidden` still holds the old kinds. The UI says shown, the graph hides them. Fast double click on the hops button runs two `load()`s and the older answer can win (only `open` is disabled). | Rebuild boxes from `hidden`; disable `hops` while loading; drop stale answers with a counter. |
| A10 | M | app.js:416-419, calendar.js:7 | Month queries are `limit 200` per kind with no total check, so the day counts silently under-report in a busy month. `graph_recent` gets 200 rows globally, so "Created or changed" is empty or partial for any month older than the last 200 changes. Every day click re-fetches all kinds and recent. | Show "more not shown" from `page.total`; ask changes by date range; cache the month's answers. |
| A11 | M | app.js:651 | Home "overdue" tile counts only the 5-per-queue sample (`askQueues({limit:5})`), the "waiting" tile uses the true total. Overdue is undercounted. | Take overdue from a separate count query or hide the tile on Home. |
| A12 | M | humanize.js:13,5 (V) | A datetime with no zone (`2026-11-12T01:00`) is parsed as browser-local, a date-only as UTC, and the hover says "UTC" for both. A valid-looking date such as `2026-13-45` passes the regex and `ago` returns "in NaN years". | Treat zoneless as UTC (append Z); check `Number.isNaN`, return the raw string. |
| A13 | M | app.js:36,413; humanize.js:14 | "today", "yesterday", the calendar's today and the heatmap use the UTC date, not the owner's. At UTC+3 between 00:00 and 03:00 the calendar highlights yesterday. Design choice (hover says UTC), but "today" is the one word a person will check. | Use the local day for relative words, keep UTC on hover. Decide and write it in ADR 0078. |
| A14 | M | dashboard.js:46-57, kindmap.js:81 | One entity dated 2099 (or 9999) makes `growth()` emit a month per month to that year (up to ~90k points) and the map slider hundreds of steps. Only old dates are folded (the 1% rule), future ones are not. | Clamp the end to today, or fold outliers from the end as well. |
| A15 | M | markdown.js:67,15 (V) | A wikilink without `kind/id` (`[[Fabrikam]]`, a waiting link) or with a space in the target (`[[person/Robin Vale]]`) prints its raw brackets in the body. Bodies are full of them (CONTEXT: waiting link). | Draw the alias or target as muted text with a title "not created yet". |
| A16 | M | markdown.js:28,91 (V) | Every link gets `target=_blank`, including `#...`. A `[top](#section)` link opens a new tab on `/ui/#section`, which routes to Home. Headings have no ids anyway. | `external()` only for http(s)/mailto; same-tab for `#`. Optionally slug heading ids. |
| A17 | L | markdown.js:129-133 (V) | `keepLinksWhole` runs on raw text, so a table-looking line inside a code fence shows `\|` in the code. Tables without a leading pipe still split `[[a\|b]]`. | Do it as a token pass inside table cells. |
| A18 | L | markdown.js:117-127 (V) | Task items in a loose list (blank lines between) start with a `<p>`, so `[ ] a` shows as text. Footnotes, table alignment (`token.attrs` dropped) and code-fence language are not drawn. Checkbox has no label. | Look inside the first `p`; add `aria-label` from the item text. |
| A19 | M | app.js:926-939 | Play uses `setInterval(step, 900)` while `step` awaits a network read. A slow read makes steps overlap, `index` skips months and the slider jumps. A timer outlives the page until its next tick. Slider drag fires one request per input event. | Chain with `setTimeout` after the await; debounce `input`; clear on navigation. |
| A20 | M | app.js:207,804,940 | Graphs and the map are pointer-only: no tab stop, no key, no list alternative. Canvases ignore `devicePixelRatio` (blurry on retina), are never re-laid out on resize and read dark mode once. | Add a keyboard-reachable list of the same nodes; scale by dpr; relayout on resize. |
| A21 | M | app.js:571 | Board: an item whose value is not in `field.enum` (a retired status) appears in no column and vanishes. | Add an "Other" column. |
| A22 | L | app.js:126,441 | `class: "chip ${row.tone || row.chip}"` puts a vault value into a class list. A status of `hidden` or `sr-only` restyles the chip (no script risk). | Whitelist tone, never the raw value. |
| A23 | L | app.js:40-47 | `loadModel` failure is swallowed: no look, no panels, no queues, no banner. `hashchange` before the model arrives routes against an empty model. Nothing is shown until `ontology_ui` returns (blank page). | Show "Could not read the vault's types" and a Loading state. |
| A24 | L | app.js:240-254 | A related panel with 40+ backlinks shows "Linked from 212" and lists 40. Panels of 10 show total 87 and 10 rows. Neither says "more" or links to the list. | "Show all" link with the total. |
| A25 | L | ui_static.py:1-9, serve.py:499 | Docstring says the API takes "the token in the request header"; no surface has a token (ADR 0078, serve.py:499). Stale text. | Reword. |
| A26 | L | tests/ui/test_app.py | No test runs app.js at all (980 lines: routing, races, panels, map). The kind-name guard compares only exact strings and keys, so prose naming kinds ("speakers, list entries") passes. Triage test has no missing-`when` case, markdown test no wikilink-without-ref or `#` link case. | Add a jsdom (or node fake DOM) smoke for route + stale paint. |

Tidy-up: dead `dueFact` (panels.js:95), unused `utcMs`, `DAY`, `iso` (calendar.js:9-11), `at` (app.js:569). Duplicates: `SCALARS`, `day`, `daysBetween` (panels.js:17,14-15 / triage.js:9,28-29), `pluralOf` (app.js:48 / panels.js:44), `refOfUri` / `refOf` (app.js:113 / graph.js:4), `WIKILINK` + entity-ref regex (app.js:16,84 / markdown.js:9-10), `DAY` in 5 files, the canvas click handler (x3), `LIMIT=200` (4 places), `monthOf`/`iso`. Shadowing: `view` (app.js:828 hides the container), `look`, `pick`, `row`, and `kindOf` means two things (model.js vs panels.js). Magic: `"me"`/`"others"` owner names (app.js:58-67, triage.js:75), ring widths, 900 ms, 0.08, 0.01. Global state: `model`, `navigation`. console.log: none (one deliberate `console.error`, app.js:967).
Kind naming (ADR 0082 s1): no script names a kind in code; guard test passes. Fixed field names are hard-coded (`derived_from`, `when`, `ancestors`, `handle`, `ref`) and the people `me`/`others`; text names kinds in prose (app.js:330 comment, :641 string).
Checked and fine: path traversal in ui_static (`/` and `\` refused, suffix list), CSP, Host/Origin guard (serve.py:182), no HTML sinks, safe-href filter, navigation counter on every page paint, panel callbacks guard `view.firstChild`.

## Part B. User-visible text

Rules used: CONTEXT.md says the classifier is **type** (never "kind" for owner words), a2kay verbs and field names are not owner words, one name per thing, no "(s)" plurals.

| file:line | string | problem | proposed |
|---|---|---|---|
| index.html:27 | `Kinds` | glossary word is Type | `Types` |
| index.html:19 / :20 | `Browse` goes to a page titled `Home` | two names, one page | `Home` both |
| index.html:20, app.js:352,631 | nav `Triage`, h2 `Triage`, Home block `Waiting for you` | CONTEXT: triage is for the inbox; this lists queued items (action items) only. Three names | `Waiting for you` everywhere, or show inbox too |
| app.js:41-48 `pluralOf` | `Inboxs`, `Researchs`, `Country` + "s" | adds "s" to words that need "es"/"ies" (`Inbox`, `Research` are glossary kinds) | use the type's plural from the ontology, or a rule with x/h/y |
| app.js:586 | nav link `Action items` (queue history) | same name as the Triage list, unclear | `Action items, history` |
| app.js:67 / :358 | `Me`, `Others`, tiles `mine`, `waiting on others` | owner voice is "you" on Home | `You`, `yours`, `waiting on others` (and count owner-less items as "no owner") |
| app.js:358 | `longest wait` | value is a bare span | `longest wait: 3 months` |
| triage.js:44-46 | `Waited over a month`, `Two to four weeks`, `Under two weeks` | first title is a sentence, others are spans | `Over a month`, `2 to 4 weeks`, `Under 2 weeks` |
| app.js:353,458,393,289 | `Nothing waits.` `Nothing yet.` `Nothing here.` `Nothing found.` `None.` `Empty.` `Nothing inside.` `Nothing on this day.` | seven empty phrasings | one pattern: `Nothing to show yet.` / `No results for "x".` |
| app.js:656-658 | Home Recent with no rows | block is blank, no text | `Nothing has changed yet.` |
| app.js:641 | `Entities with a file of their own; the items inside them (speakers, list entries) are not counted.` | jargon, names kinds, long | `Counts only entities that have their own page.` |
| app.js:604,609 | `${total} things happened in the last year`, `${total} in the last year` | "1 things"; vague | `${n} changes in the last year` (singular rule) |
| app.js:607 | svg title `2026-11-12: 3` | no noun | `3 changes on 2026-11-12` |
| app.js:622 | `${first} to ${last}: ${max} dated` | unclear | `${max} dated entities, ${first} to ${last}` |
| app.js:615 | `Not enough dated history yet.` | ok | keep |
| app.js:190 | `Walking the links…` | "walk" is the verb name | `Loading links…` |
| app.js:164,205-206 | `Show graph`, `2 hops` / `1 hop` | the button shows the next state, "hops" is jargon | `Show links`, `Include links of links` / `Only direct links` |
| app.js:198 | `Showing the first N entities; there are more.` | ok; "1 entities" not handled | singular rule |
| app.js:195,778 | filter labels `labelOf(edge)`, `labelOf(kind)` | raw field and type names | ontology label |
| app.js:170,786 | aria `Graph of what this entity links to`, `The most linked entities of the vault` | ok but canvas has no text alternative (A20) | add list |
| app.js:782 | `1+ links`, `top 40` | `1+` odd, "top" vague | `at least 1 link`, `up to 40 entities` |
| app.js:785 | `Pick kinds and days, or just draw the most linked. Fewer entities read better.` | "kinds" | `Pick types and dates, or draw the most linked. Fewer entities read better.` |
| app.js:798 | `${n} entities, the most linked; there are more (narrow the kinds or days)` | "1 entities"; "kinds" | `Showing the N most linked entities; narrow the types or dates to see others.` |
| app.js:810 | `since to until` with aria `From`/`To` | ok | keep |
| app.js:821 | `Drawing the kinds…` | kinds | `Drawing the map…` |
| app.js:835,837 | aria `Month shown`; label `now` / `2026-03` | slider announces a number; ISO month | add `aria-valuetext` "March 2026" |
| app.js:902-904 | `New in the last 30 days`, `Kinds that link in groups`, `Entities with no link at all` | last one lists types, not entities; `no links to other kinds`; `3 of 10` unclear | `Types with no links to other types`; `3 of 10 entities have no links` |
| app.js:906-908 | `${x}: N linked kinds.`; `The vault now. Size is how much a kind holds; ...` | "1 linked kinds"; paragraph of legend; `The vault now.` is not a sentence | legend as 4 short lines; `Showing: now` / `Showing: end of March 2026` |
| app.js:907 | `Open ${label}`, `· click it again or empty space to go back.` | ok | `Click again to go back.` |
| app.js:262-263 | crumbs end with ` / ` before the title; `<code>` shows id | trailing slash; raw id | drop trailing; keep id muted |
| app.js:266 | `No body.` | ok | `No text yet.` |
| app.js:238,66,220 | panel titles `Fields`, `Contains`, `Links`, `Linked from`, `Graph`; link panels use the raw field name via labelOf | field names leak (`Derived from`, `Sources`) | use the ontology label |
| app.js:126, panels.js:136,125 | chips show raw `status` and `edge`: `not_mine`, `derived_from` | underscores leak | `label()` them |
| app.js:292 | search chip `hit.type` | raw `action_item` | `kindChip` |
| app.js:288 | `Search: ${text}` with no result count | 25 cap silent | `25 results for "x"`; `Showing the first 25` |
| app.js:315 | `Copy for agent` / `Copied`; title `Copy a request to hand to your agent` | ok | keep |
| triage.js:34-38 | copied prompt names `update(ref, version, review={line_key, decision})`, `confirmed, waiting, done, not_mine or dismissed` | verb names are fine for an agent, but not checked against the current verb | pin in a test |
| app.js:341 | `from `, `No origin` (:402) | `origin` is a glossary term, "No origin" odd | `No source` |
| app.js:391,577,392 | queue tabs `all`, status class names; board column `h3` raw enum value; `${label} board (N)` | raw values, lowercase | `label()` them |
| app.js:385 | day `undated` | ok | `No date` |
| app.js:421-423 | `‹` `›` (no label), `Today`, `Mon..Sun` | arrows unnamed | `aria-label="Previous month"` / `Next month` |
| app.js:437,446 | `today (2026-11-12)`, `✨ new`, `✎ changed`, `Created or changed` | emoji only in text; ok | `New`, `Changed` |
| app.js:429 | chip title `Task: 3` | no unit | `3 tasks` |
| app.js:480,492 | `N to look at`, `ok`, `checking…`, `All quiet` | `ok` vs `All quiet` | `Nothing to fix` both |
| app.js:474,506,518 | error prefix `admin_health: ...`, `graph_validate_vault: ...`, `could not read: ...` | **verb names leak** | `Could not check the vault's health` |
| app.js:523 | `vault_writable is false`, `dot_a2kay_present`, `graph_db_present`, `config_readable` | field names leak | `The vault is not writable`, etc. |
| app.js:510 | `${n} ${key with underscores replaced}` | raw validator keys (`broken refs`) | map to glossary words |
| app.js:528,538,539 | `commit(s) not pushed`, `link(s) pending in the projection queue`, `entity(ies) waiting to be embedded` | "(s)" and internal names | `3 commits not pushed`, `3 links waiting to be filed`, `3 entities waiting for search` |
| app.js:530,542,553 | facts `history`, `unpushed`, `kinds registered`, `embedded`, `stage`, `rerank`, `instance` | internal | `Types in the vault`, `Search ready`, `Ranking` |
| app.js:551 | `not ready: ${stage} ${message}`; `lock is ${state}` | stage name | keep message only |
| app.js:540 | `job X: failed (error)`, `never ran`, `every ${schedule}` | ok | keep |
| app.js:492,495-505 | `Vault health`, `Pipeline state`, `Server state`, `Data quality`, `Run the data checks`, `These read the whole vault and can take a while.`, `Checking…` | `Pipeline state` vague | `Search and jobs` |
| app.js:333,402 | h1 vs h2: entity page h1, other pages h2 | heading order | one h1 per page |
| app.js:733,745 | twisty aria `Show what it contains` stays when open; `Nothing inside.` | label never flips | `Hide` when expanded |
| index.html:13 | `Search the vault` | good | keep |
| humanize.js:31-33 | `5 min ago`, `3 h ago`, `in 2 h`; elsewhere `3 days ago` | abbreviations mixed with words | `5 minutes ago`, `3 hours ago` |
| humanize.js:18-21 | `0 days`, `0 days old` (panels.js:101) | wrong for today | `new today` |
| humanize.js:42,46 | `last month` for 30-59 days, `12 months ago` at 360 days then `last year` at 365 | jump | ok after fixing thresholds |
| panels.js:98 | `overdue by 3 days`, `due 2 days ago` | ok | keep |
| panels.js:118 | `started`-style fact: `${label} ${ago}` e.g. `due in 3 days`, `closed 3 days ago` | label from raw field name (`Closed at`) | `label()` already strips `_at`; ok |
| app.js:277 | `(waiting for its target)` shown for a kind-list row with no title | misleading, the row is not a waiting link | `Untitled` |
| app.js:18-21 | server error shown as is (route catch, app.js:968) | includes trace id in Home but not elsewhere | one `plain(error)` helper (first clause only) |

No Cyrillic in any file. Strings with no problem were not listed (button `Draw`, `Filters`, `Today`, `Recent`, `Problems`).

## Counts
Part A: 26 findings (H 3, M 16, L 7) plus a dead/duplicate list. Part B: 56 rows.
