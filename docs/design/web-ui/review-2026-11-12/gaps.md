# Web UI: earlier design vs what was built (review 2026-11-12)

Scope: docs/design/web-ui/*, docs/research/{kb-navigation-ux,web-ui-stack,mcp-apps-as-web-ui}.md, spikes/*, vs
`src/a2kay/ui/*`, `src/a2kay/transport/owner_api.py`, ADR 0078/0082, epics pc94/bfxg/d824, `tests/ui/*`.
Read-only review; nothing in src/tests touched. Verdicts: DO / REFUSE / UNTESTED.

## 0. Root cause

Not an implementation drift. ADR 0078 (owner, 2026-11-09, after the design docs) says "v1 is read-only, strictly",
item 6 "static bundle, no build step, text nodes, never HTML", item 7 "no auth, no Host/Origin check". It reverses
D1, D1a, D2 and the guardrails in one page and never mentions them. The design folder was not marked superseded, so
two contradictory owner rulings sit side by side. Everything below follows from that.

## 1. Decision table

| earlier decision / need | status | evidence |
|---|---|---|
| D1 design B: one render path, two transports (browser + MCP App) | not built, contradicted | `owner_api.py:1-12` JSON `POST /api/<verb>`, no Python HTML, no dispatcher, no `ui_render` |
| D1a htmx 4 + callServerTool extension | not built, obsolete | `app.js:19` plain `fetch`; ADR 0078 item 6 bans a framework "unless a view needs one"; zero htmx in `ui/` |
| D2 edit entities with ontology form, Markdown body | not built, contradicted | ADR 0078 item 3; `app.js:2` "nothing here writes"; `owner_api.py:6` write verbs answer 404 |
| D2a body editor (textarea then CodeMirror) | not built | no editor; markdown-it only renders (`markdown.js`) |
| D3 `read` returns links+title+edge+dir, ancestors | built as designed | backend, not UI: `entity_view.py:261`; UI uses `entity.ancestors`, `.links` (`app.js:262`, `panels.js:65`) |
| Ontology-driven pages (design C `layout_for`/widgets) | built differently, better | design: Python widgets per request. Built: `ontology_ui` verb + JS `plan()`/`fieldLayout()` (`panels.js:56,78`), ADR 0082 |
| Live update / change feed | not built | no feed (bead a2kay-6mm open); only a map playback timer (`app.js:938`). Pages are fetched once per hash change (`app.js:952-978`) |
| Link picker (find, target-type only) | not built | needs the form; `find` verb exists (`search_search` used for search page only, `app.js:286`) |
| Tag suggestions via `counts` | not built | backend still capped at 20 values, no prefix (refresh-backend §A) |
| Sidebar `contained_in` tree | built as designed | `treeRow` lazy twisty over `graph_contains` (`app.js:731-757`), kind-grouped catalog `app.js:673` |
| Cmd-K search / palette | not built, obsolete by owner | d824 spec "Dropped on purpose: a command palette (owner, 2026-11-11)"; plain header search -> results page (`app.js:286`, `index.html:13`) |
| Breadcrumbs | built as designed | `app.js:262`, bead d824.7 closed |
| Typed Relations / Mentions / Backlinks tiers | built differently | tiers by ontology: link-field panels, "Links" for undeclared edges, "Linked from" via `backlinks_of` (`panels.js:56-71`). No separate Mentions tier; no `link_counts` shown |
| Body wikilink resolution to title / unresolved | not built, regressed | `markdown.js:65-72` renders `[[ref|name]]` as `#/e/ref` with the written text; no title lookup, no unresolved mark, dead link possible. Backend gap (20-row cap) never reached the UI |
| Version / conflict handling | not built | no edit, so no `version` use |
| Principal `ui` | not built | in-process/api calls remain principal `cli`; `grep a2kay-ui` finds only audit_middleware MCP-client rule. 3 calls/page, no audit fix |
| First-paint `_meta["a2kay/html"]` hook | not built | `RenderMiddleware` exists, `serve.py` never passes a renderer; nothing registers one |
| MCP App transport (`ui://`, app-only tool) | not built | no `ui://` resource, no `visibility:["app"]` tool |
| Hand CSS on MCP host variables | built differently | Tailwind compiled, committed `style.css` (ADR 0078 item 6); council had called this overkill. Host theme vars not used |
| Totality (any kind renders, no 500) | built differently | ADR 0082 + guard test scanning `ui/*.js` for kind names; `settled()` per-section errors (`app.js:495+`) |
| No inline behaviour / hx-on hedge | built as designed, by accident | vanilla ES modules, no inline script; still MCP-App-compatible |
| Auth / Host-Origin check | built differently | ADR 0078 item 7 drops it (design said keep it). UNTESTED risk: DNS rebinding reads a read-only vault |

## 2. What the built UI does better, and what is worse

Better (honest):
- Ontology-derived everything (ADR 0082): new kind or plugin gets page, panels, colour, calendar, board with zero UI
  edit, test-enforced. Design C proposed this; the build delivers it with less code and one cached verb.
- Views the designs never had and the owner uses: Triage (age lanes, queues from `ui.queue`), kind map, filtered
  graph, calendar, home dashboard/heatmap, Problems page (health, jobs, pipeline), Recent. These match the owner's own
  list in ADR 0078; the designs focused on entity pages only.
- No Python HTML, no htpy, no Node at runtime, no server render path to keep in sync. ~2.5k lines JS, flat tests
  (`tests/ui/*` run JS under node, `_node.py`).
- Verbs-only is enforced by construction: the owner API is an allow-list of read verbs; writes 404.
- Page is progressive: sections paint as their reads finish; failed section shows an error, not a blank page.

Worse or missing vs "replace Obsidian, then edit, then MCP App":
- Cannot replace Obsidian: council's risk ("read-only alone will not replace Obsidian") is exactly what shipped. Every
  edit still goes to Obsidian or an agent. VERDICT: this is the largest gap.
- Body renders with unresolved/untitled wikilinks and no mention/backlink context inside the text.
- `entity_read({ref})` with no `section="*"` (`app.js:259`): body is cut by the 12,000 B reply cap (backend-needs: full
  body needs `section="*"`). UNTESTED whether long notes show truncated; check before calling it a reader.
- No live refresh: after an agent writes, the page is stale until navigation. No change feed exists server side.
- No search palette; search is a full-page result. Cold-search time (6 s after idle) unmeasured for the page.
- Principal `cli` for every owner API call: sees all, bypasses consent. Acceptable only while sensitivity is off.
- Bead hygiene: a2kay-d824 still open with .6 and .8 open though dashboard and map exist in `app.js`.

## 3. Contradicted, stale, still valid

Contradicted by code or ADR (mark SUPERSEDED, do not delete the research they cite):
- README.md §0 D1, D1a, D2 for the shipped UI; §2 "Mount /ui + Mount / token-gated"; §5 milestone 1-8, 10-11;
  F1, F2, F4, F5 (the transport forks). Keep D2/D2a/F6 as the edit plan.
- design-a (Python `render(view)`), design-b (dispatcher, byte-equality), design-d (Preact bundle + `ui_*` tools):
  all describe an architecture that will not be built. DELETE after mark; keep one line each in README §7.
- design-c: `layout_for`/Widget in Python is superseded by ADR 0082; its field-grammar widget list is still the best
  starting inventory for edit inputs. Keep as reference for the edit form only.
- guardrails.md: import contracts, crawler, CSP-header test, SSE shutdown, vendor manifest: mostly moot (no Python
  render, no SSE). Totality and path-leak checks reimplemented differently. MARK SUPERSEDED.
- backend-needs.md: already known stale (`facet=` is `counts`, 24K cap). Replace by refresh-backend.md; delete the old.
- search-cold-start.md: still relevant only if a palette is revived; otherwise archive.

Still holds:
- Edit design: D2 (entity not file), form from ontology (F6 (a)), `entity_update` with `version`, conflict returns
  the read shape (`current_view`), validation findings (ADR 0072), defaulted-field rule. All exist on the backend today.
- `mock/edit.html` pattern and the Markdown-native body decision. CodeMirror 105 kB gz is now a vendored-single-file
  question under ADR 0078 item 6 (it already allows one pinned library; markdown-it set the precedent).
- MCP App gating on the Claude Desktop checklist (mcp-apps-idiom.md L110-131): never run; nothing about it changed.
- The no-`allow-forms` form pattern (`type=button` + shell keydown + submit preventDefault): still correct for any
  edit form that must run in a sandbox. Vanilla JS adopts it unchanged (htmx was incidental).
- refresh-backend gaps still open: change feed (a2kay-6mm), `defaulted` on read, mention rows past the 20 cap, counts
  cap/prefix, field defs only under `purpose="write"` (no link target, sensitivity), principal `ui`, history verb.

## 4. Real path to editing, given the JS client

Backend already has: `entity_update` (diff + `version`), conflict with current state, `validation_failed` findings per
field, `create(parent)`, `find(type=[...])` for the link picker, `intro(kind, purpose="write")` for field defs.
Missing: tag counts beyond 20 values; `defaulted`; link target as data; a `ui`/owner write principal.

Steps:
1. DO ADR 0078 amendment first: allow writes behind the owner API (new `write` allow-list, POST only, same-origin
   check restored). Without it the build contradicts its own ADR. Today item 3 forbids this outright.
2. DO owner API write allow-list: `entity_update` only first (not create/delete). Same `call()` path, same error shape.
3. DO the form in `ui/edit.js`, driven by `ontology_ui` fields (already has type, enum, link target kind, list) so no
   `purpose="write"` call; widget map: enum->select, link->picker over `search_search`/`graph_query` filtered by target
   kind, list->chips, text->textarea. Save sends changed fields + `version`; render `findings` per field; on
   `version_conflict` show the server's current values and keep the draft.
4. DO body: textarea with a preview from the existing `toDom`. CodeMirror only after daily use proves need.
5. DO the `ui` principal at the same time (audit + least privilege for writes), not later.
6. REFUSE tag suggestions via a server change in v1: take the 20-value cap and type free text; fix `counts` limit when
   the chip UX is proven.
7. REFUSE live updates before edit: a re-fetch after save covers the owner's own writes.

Does client-rendered make the MCP App route easier or harder than Python-rendered?
- Easier for the shell, harder for the data path. Sandbox facts (spikes/mcp-apps.md, mcp-apps-idiom.md): `fetch` from
  the app is blocked (`connect-src 'none'`), so `/api/*` over HTTP cannot work in a host. Everything must go through
  `callServerTool` on tools the MCP server exposes (app-only visibility). That is one small transport swap in
  `api()` (`app.js:18`): `fetch` becomes a tool call. A client that already speaks verbs only is the shape design D
  predicted and the Python path does not need that swap but needs an `ui_render` tool and a second renderer.
- The 402 KB inlined resource, runtime-style CSS injection (allowed), no external scripts, `_meta` first paint with
  fallback chain, default CSP: vanilla modules must be bundled into one inline file (no Node today; ADR 0078 item 6
  forbids a bundler). That is the real blocker, not the JS.
- Verdict: client-rendered route to MCP App is HARDER than ADR 0078 admits (needs a bundle step + tool wrapper for the
  ~20 read verbs) and EASIER than Python for editing (the form already knows the verbs). Both UNTESTED in Claude Desktop:
  the 1-hour checklist has never run. Do not commit to either before it does.
- Inline card of ONE entity (the design's in-host product) is the right MCP App scope, not the whole app: ship an
  `entity.html` card using `plan()`/`fieldLayout()`, not the triage, map or dashboard views.

## 5. Five decisions the owner must take

1. Lift read-only for entity edit (amend ADR 0078 items 3, 7): DO. Edit is stated goal; keep it to `entity_update`
   via an owner-API write allow-list, with a same-origin check back. REFUSE any create/delete in the UI for now.
2. Which doc set is truth: DO mark design-a/b/d, guardrails, old backend-needs, README §2-5 SUPERSEDED by ADR 0078/0082 now
   (one commit, this review's list), so the next agent stops planning for htmx and a Python renderer.
3. MCP App: DO the 1-hour Claude Desktop checklist before any more MCP-App design. REFUSE building `ui://` until it
   reports. If forms fail the sandbox, the card stays read-only.
4. Wikilinks and long bodies before more views: DO fix `markdown.js` wikilink title/unresolved and `section="*"` body.
   These are what "replace Obsidian" is judged on. REFUSE new dashboards (d824.6/.8 close as built; update the beads).
5. Principal `ui` and the 0.0.0.0/rebind risk: DO route the owner API through a `ui` principal and restore Host/Origin
   check; UNTESTED today. This is cheap and gates writes in item 1.
