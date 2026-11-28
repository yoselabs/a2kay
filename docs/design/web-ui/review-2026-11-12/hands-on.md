# Web UI hands-on review, 2026-11-12

Build: main @ 028926ce (0.1.0+744). Run: `a2kay serve --transport http --port 18842`, `A2KAY_FAKE_MODELS=1`, throwaway
config home + vault under a temp dir (49 files: 5 org, 8 person, 3 project, 10 task, 5 conversation with action items,
2 doc incl. a 300 KB one, journal, research, source, 3 inbox). Second empty vault on :18843. Chrome (channel=chrome,
headless) via Playwright. Viewports 1440x900 light, 1440x900 dark, 390x844 mobile. Servers stopped, temp dirs deleted.

Screenshots: `shots/<view>-<light|dark|mobile>.png`; empty vault: `shots/empty-*`; raw metrics: `shots/results.json`.
Caveat: fake models, so search ranking and "semantic" behaviour are NOT judged (see S-search note).

## Metrics (light, desktop)

| view | first content | /api calls | notes |
|---|---|---|---|
| home | 0.08 s | 7 | |
| map | 0.04 s | 4 | |
| graph | 0.04 s | 3 | blank until Draw |
| calendar | 0.09 s | 14 | 12x graph_query, one per kind/day set |
| triage | 0.08 s | 4 | |
| problems | 0.06 s | 12 | |
| kind list | 0.06 s | 3 | |
| entity (person/project/conv/doc) | 0.07-0.09 s | 9-11 | 6 graph_query for the rail panels |
| entity task | 0.08 s | 4 | |
| search | 0.08 s | 3 | |

Performance is fine; every view paints in <0.1 s on a 49-entity vault. Every navigation re-fetches `ontology_ui` and
`meta_intro` (cheap, but 2 of 3 calls on a kind list). Console is clean except the defects below.
No failed requests except the intended `entity_read` 400 on a missing entity. One 404 console error on first cold load of
Home (not reproducible on reload; likely `/favicon.ico`).

## Defects (severity, repro, shot)

Severity: S1 loses/misleads data or breaks a flow, S2 clearly wrong or hard to use, S3 polish.

### S1

1. **Huge body is silently truncated.** Open `#/e/doc/huge-audit-report` (302 KB, 400 sections). Page shows "Section 0"
   (742 chars) then the Graph box. The API returns `meta.truncated: true` and an `outline` of `lines:1-128` chunks; the UI
   ignores both (no `truncated` handling in app.js entity path). No notice, no "load more", no outline. A reader thinks the
   doc is 1 paragraph. Shot: `huge-light.png`, `huge-mobile.png`.
2. **Uncaught TypeError on entity pages that have a link with no target.** `#/e/project/zephyr-launch`, `#/e/doc/pilot-brief`
   (both contain `[[person/temp-ghost]]`, a body link whose target was removed). Console: `Cannot read properties of
   undefined (reading 'split')` at `panels.js:13 kindOf` <- `panels.js:136 shape` <- `app.js:249 fillPanels`. Rail panel
   building aborts: the project page shows no "Links" panel (person/org page shows one). Nothing visible tells the user a
   panel is missing. Shot: `ent-project-light.png`, `ent-doc-light.png`.
3. **Unknown route silently shows Home.** `#/nonsense/xx` renders Home with Browse highlighted; `route()` has a bare `else showHome()`.
   No 404, no "no such page". Shot: `bad-route-light.png`.
4. **Missing entity is a bare error string.** `#/e/person/nobody` renders only red `not_found: person/nobody` at top-left,
   no heading, no way back, no search suggestion; console gets a 400 plus a stack. Body links to missing targets look exactly
   like working links (blue, clickable) and lead here (`person/temp-ghost` in pilot-brief). Shot: `broken-entity-light.png`.
5. **Mobile: the full sidebar stacks above content on every page.** At 390x844 the nav + "Kinds" block takes ~440 px, so
   the page title starts at y=480 (half the screen), on every view, and each navigation puts the user back above the fold.
   No hamburger or collapse. Shots: `home-mobile.png`, `calendar-mobile.png`, `map-mobile.png`, `graph-mobile.png`.

### S2

6. **Mobile horizontal overflow.** A long unbreakable title overflows: `#/e/task/5` doc scrollWidth 439 > 390, h1 text runs
   past the viewport and the sticky header is cut (`ent-task-mobile-full.png`). Graph filter row overflows to 537 px
   (`graph-mobile.png`): the selects "1+ links", "top 60" are cut off.
7. **Wikilinks show the raw ref, not the title.** Body `[[org/fabrikam]]` renders as `org/fabrikam`; the rail shows the same
   link as "Fabrikam". Obsidian shows the note name. Action item titles show literal brackets: "Follow up with
   [[org/fabrikam]]" in Triage, Calendar day panel, the conversation rail and "Linked from". Shots: `ent-person-light.png`,
   `triage-light.png`, `calendar-light.png`, `ent-conv-light.png`.
8. **No keyboard shortcuts.** No Cmd/Ctrl-K, no `/`, no Esc handler anywhere (zero `keydown` listeners in app.js). Search can
   only be reached by Tab (2nd stop) or mouse. No skip-to-content link; Tab passes through 9 nav links + 3 summaries before
   reaching content. Focus is visible (1px #005fcc auto outline on links, ring on the search input): good.
9. **Page `<title>` is "A2K" on every view.** Tabs, history and bookmarks all read the same, including entity pages.
   `page_title_entity: "A2K"`.
10. **Kind browsing hidden in a 3-level collapsed tree.** Sidebar "Kinds" shows only CORE / KERNEL / OWNER, all collapsed;
    kinds are two more clicks down (Kernel > People > Org) and then each kind expands to list EVERY entity by name (49 rows
    here; the owner's vault would be thousands). Expanded tree also lists empty/non-entity kinds: "Ask Empty.", "Profile
    Empty.", "Excerpt Empty.", "Record Empty.", "Speaker Empty.". Shot: `sidebar-all-open-light.png`.
11. **Kind lists are bare.** `#/kind/task` is a plain list of titles: no status, due, urgency, date, sort or filter; the
    task board has them, the list does not. `#/kind/conversation` shows no dates. Person list is alphabetical with no detail.
    Shot: `kind-task-light.png`.
12. **Graph is blank on arrival.** `#/graph` shows only filters; nothing draws until "Draw" is pressed, and the hint says
    "just draw the most linked", which the page could do itself. After Draw the canvas has no keyboard access
    (`tabindex=-1`), many nodes have no label, and a row of nodes lines up on one horizontal line at the bottom edge
    (clamped layout). Date inputs are native `mm/dd/yyyy` (US-only). Shots: `graph-light.png`, `graph-drawn-light.png`.
13. **Map clips discs/rings at the canvas edge** (Task, Research, Journal, Doc nodes touch/cross the top and bottom edge;
    shaded group areas are cut). On an empty vault the canvas is a 600 px blank rectangle with a live slider
    (`empty-map-light.png`). Shot: `map-light.png`.
14. **Server down = "Failed to fetch".** Stop the server mid-session and navigate: the view shows only red `Failed to fetch`
    (`server-stopped-light.png`); Home shows `could not read: healthz: Failed to fetch` / `could not read: admin_health:
    Failed to fetch`. No banner, no retry, no "server stopped"; the page never recovers by itself. Reload = browser error page.
15. **Counts disagree.** Home tiles sum to 39, heatmap "36 in the last year", growth "39 dated", Problems "entities 49".
    The explanatory line ("Entities with a file of their own; the items inside them (speakers, list entries) are not
    counted.") hints at why but the numbers still look wrong.
16. **Contrast.** `.nav-title`, sidebar group summaries ("KINDS", "CORE"...) are slate-400 (oklch 0.704) at 11 px on
    near-white: about 2.5:1, fails AA. Many labels are 10.9-11 px (`.count`, `.kind code`, tile labels, graph filters).
    Dark mode is fine.
17. **Search results show raw markdown.** Snippets read `## Summary We discussed the pilot.`,
    `## Overview Acme and **Fabrikam** are discussing a pilot. See ... | Phase | Owner | Budget | |-------|`. No highlight of the
    match, no result count, no scores; a snippet that equals the title ("Pilot brief / Pilot brief"). With fake models,
    nonsense query `zzzqqq` returns 25 results; cannot judge ranking here, but the page gives no signal of relevance either.
    Shots: `search-light.png`, `search-none-light.png`.

### S3

18. **Kind icon inconsistency.** Chips mix an emoji (`🗂️ Person`, `🗂️ Org`, `🗂️ Project`, `🗂️ Research`, `🗂️ mention`) with
    letter monograms for the rest (`T Task`, `C Conversation`, `A Action item`, `D Doc`, `I Inbox`, `J Journal`, `S Source`).
    On Home tiles it reads like a typo ("T Task", "10 / T Task"). One emoji for four unrelated kinds.
19. **Calendar chips are cryptic.** Cells show `A 2`, `C 1`, `I 3`, `T 1`, `J 1` with no legend. The day panel headings
    are `A Action items`, `C Conversations`, `I Inboxs`, `T Tasks`. Monthly cells carry no hint of what a count is.
20. **Naive plural.** "I Inboxs" (calendar heading), "Researchs 1" (project rail panel).
21. **Back does not restore scroll.** Scroll to 400 on a person page, click a link, Back: scrollY 0. History and deep-link
    reload otherwise work (`#/e/person/robin-vale` reloads to the same page; back/forward restore routes).
22. **Empty vault has no onboarding.** Home: heading "WHAT THE VAULT HOLDS" followed by blank space, then "0 in the last
    year", an empty heatmap grid, "Not enough dated history yet.", "All quiet". No "your vault is empty, here is how to add
    things". Kind list says "None.", search "Nothing found.", triage "Nothing waits.": consistent but cold.
    Shots: `empty-home-light.png`, `empty-map-light.png`.
23. **Heading structure.** No `<h1>` on Home/Map/Calendar/Triage/Kind/Search/Problems (top heading is `h2`); the first
    heading in DOM order is the sidebar's `H2: Kinds`, before the page heading. Entity pages have a proper `h1` then body `h2`.
    3 unlabeled inputs per page with task lists: the body's disabled checkboxes (rendered, not toggleable).
24. **Entity page "Graph / Show graph" box sits between body and nothing** on short pages and costs a click for the one
    thing an Obsidian user expects (a local graph); no backlinks count in the title area. Fields panel shows
    `Started 3 h ago  Duration 30 min` as a ghost sub-row under Medium, in smaller grey text.
25. **Conversation list row in rail** shows `3 h ago  call  1800` (raw seconds, no unit).
26. **Task board "dropped" column** is an empty header with no cards; due dates are shown only as a clock icon with
    "3 days ago", "in 5 days" (no label saying it is the due date).

Landmarks present: header, nav (aria-label Views), main, aside (aria-label Sidebar). Search is `role=search` with label.
No `<img>` at all, canvases have `aria-label`. No console errors/warnings other than items 2 and 4 (and the one cold 404).

## What an Obsidian user would miss

- Wikilink display as note titles; hover preview of linked notes; unresolved-link styling (dim/red) rather than a link that
  dead-ends in a raw error. 
- Cmd-K quick switcher, `/` to search, Esc; outline/table of contents for long notes (the server even returns one);
  local graph inline; backlinks with context snippets (the "Linked from" rail lists titles only, no surrounding text).
- Tags/properties view and filtering by field; sortable list of a kind; tabs/panes; page title in the browser tab.
- Search highlight, and operators.
- Editing: the UI is read-only (checkboxes disabled, no edit entry point).

## Design critique

- **Hierarchy.** Entity pages are the strongest: large h1, kind chip + id, readable measure (~700 px), rail of grouped
  panels. Home is a flat stack of equal-weight blocks (tiles, a 53-week heatmap at full width, a growth area chart that is
  just a straight line for a young vault) and the useful bit ("Waiting for you", "Recent") is below the fold at 900 px.
  The heatmap and growth chart are 40% of the first screen for decoration.
- **Density.** Triage and Task board are good: dense cards, avatar chips, ages. Kind lists and search are the opposite:
  bare rows. Sidebar is quiet and lean but the Kinds tree is both hidden and unbounded.
- **Consistency.** Two ways of naming things: "Browse" is Home; "Action items" is the nav, "Triage" is also action items
  (10 items in both). Chip styles differ (emoji vs monogram vs plain lowercase word on search: `doc`, `conversation`).
  Title case vs lowercase chips (`open`, `mention`, `doc`) vs `D Doc`.
- **Wrong feel.** Raw ids and `[[ ]]` in titles, error codes as copy, silent truncation, silent fallback to Home. The UI
  trusts the data; when data is odd it shows internals.
- **Dark mode** holds together (home, calendar, entity checked) with correct tokens; no unreadable text noticed.

## User-visible text that is odd, jargon, wrong or inconsistent

Quoted exactly, with location.

- `Browse` (nav) = the Home page whose heading is `Home`.
- `Kinds` / `CORE` / `KERNEL` / `OWNER` / `System` / `People` / `Reasoning` (sidebar): plugin and grouping jargon; "Owner" reads as a person.
- `Ask  Empty.`, `Profile  Empty.`, `Excerpt  Empty.`, `Record  Empty.`, `Speaker  Empty.` (expanded sidebar).
- `WHAT THE VAULT HOLDS` (home, blank when empty); `THE LAST YEAR` / `36 in the last year` / `2026-10 to 2026-11: 39 dated` (home).
- `Entities with a file of their own; the items inside them (speakers, list entries) are not counted.` (home): internal model leaking.
- `10 / T Task`, `5 / C Conversation`, `3 / I Inbox` (home tiles): monogram prefix.
- `10 overdue... 0 overdue / 10 waiting` and `Waiting for you` showing `0 overdue`, `10 waiting` (home): "waiting" vs triage "waiting on others".
- `0  overdue`, `5  mine`, `5  waiting on others`, `3 weeks  longest wait` (triage tiles).
- `TWO TO FOUR WEEKS`, `UNDER TWO WEEKS` (triage groups), `Copy for agent` (button on every triage row; unexplained).
- `others — Robin Vale`, `OV` and `ME` avatar monograms (triage, calendar): "OV" is "others" with no meaning to the user.
- `due next week` shown for an item due 2026-11-20 created 3 weeks ago (triage, same item "3 weeks old").
- `A 2` / `C 1` / `I 3` / `T 1` / `J 1` (calendar cells); `I Inboxs`, `T Tasks`, `A Action items`, `C Conversations`, `Created or changed`, `today (2026-11-12)` lowercase heading.
- `Researchs 1` (project rail panel).
- `The vault now. Size is how much a kind holds; the strongest links are drawn; an amber ring is a kind with a big share of what is new; a dashed ring is a kind with no links to the others; shaded areas are kinds that link among themselves. Click a kind to see all of its links.` (map): one run-on legend; `Play` + slider + `now` with no label; `Map 10`, `KINDS THAT LINK IN GROUPS`, `Entities with no link at all`, `NEW IN THE LAST 30 DAYS` `8 · 25%`.
- `Pick kinds and days, or just draw the most linked. Fewer entities read better.` (graph); `1+ links`, `top 60`, `Draw`, `mm/dd/yyyy to mm/dd/yyyy`, `34 entities.` while the filter says top 60.
- `not_found: person/nobody` (missing entity; also `Failed to fetch` on server down).
- `Search: pilot`, `Nothing found.` (search); snippets `## Summary We discussed the pilot.`.
- `mention` (chip on the Links rail, e.g. `Fabrikam  mention`): edge name; and "Links" shows the same Fabrikam already shown under "Employer".
- `Linked from 15` (person rail) mixing 3 projects, 1 doc, 10 tasks, 1 conversation.
- `Started 3 h ago  Duration 30 min`, `3 h ago  call  1800` (conversation, person rail).
- `new just now`, `✨ new 4 min ago` (recent): "new" never explained.
- `Vault health ok`, `Pipeline state ok`, `Server state ok`, `history untracked unpushed 0`, `kinds registered 21`, `embedded 494 / 494 (100%)`, `jobs adopt-inbox every 2m: success; import-calls every 5m: ...`, `Run the data checks`, `These read the whole vault and can take a while.` (problems). `embedded 494/494` vs `entities 49`: chunks vs entities unexplained.
- `Show graph` (entity), `What` / `Overview` (body headings are the author's).

## Not covered / limits

- Fake models: search quality, "semantic" labels and reranker behaviour not evaluated.
- Real vault size: the tree and lists were only tried at 49 entities; the sidebar's "every entity under every kind" will
  not scale (item 10), not measured.
- Print, touch gestures beyond a mobile emulation, screen reader run (DOM audit only).
