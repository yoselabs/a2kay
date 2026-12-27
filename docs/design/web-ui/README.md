# Web UI — design overview and decision draft

Draft, 2026-10-04, for the owner to decide. Sources indexed in §7. Each fork ends with a
recommendation, not a ruling. An adversarial council review (§4) changed several of them; the owner's
decisions (§0) override both where they differ.

## 0. Owner decisions, 2026-10-04

| # | decision | consequence in this doc |
|---|---|---|
| D1 | **Design B.** Editing entities from inside an MCP App, by calling tools, is a goal — not a bonus. | F1/F2/F5 rewritten: one render path, two transports (browser `fetch`, MCP App tool call). The council's "browser only" verdict is overruled. |
| D1a | **htmx: probe first, then decide.** Can an htmx extension send its requests as MCP tool calls inside the sandbox? | F2 open until the probe (`spike/htmx-over-tools`) reports. Either way the client is one small layer with two transports. |
| D2 | **Edit entities, not files.** Storage is abstracted away: the browser never sees YAML, file paths or line endings. | F6 rewritten: fields + body go through `entity.update`; the server writes storage-level Markdown. Frontmatter is not a text the user edits. |
| D2a | **Body editing is Markdown-native; Obsidian is not part of the workflow.** | Editing is in the first milestone; CodeMirror over the body only; Milkdown stays rejected (lossy). |
| D3 | **`entity.read` returns links with titles, edge names, breadcrumbs.** | Bead `a2kay-8cb`, folded into mcp-wire-v2 (branch `spec/mcp-wire-v2-amend`): `read` gains `links {ref, title, edge, dir}` (cap 20 + `link_counts`) and `ancestors`. The draft `openspec/changes/entity-read-relations/` is superseded — do not implement. UI gaps sent to wire-v2: written-link key for body wikilinks, cap shared by mentions, edge filter on `find`. |
| — | localhost, no auth now; Notion/Confluence drill-down; sidebar = `contained_in` tree (Q5). | unchanged |

## 1. Summary

All the work converged on one shape: a UI served by the same `a2kay serve` process, at `/ui`
beside `/mcp`, that reaches the vault only through verbs (in-process router calls) under a `ui`
principal, renders typed entity pages with relations in both directions, and keeps fragments free
of inline script so the views could later run as an **MCP App** (an HTML view a chat host such as
Claude shows in a sandboxed iframe, fed by tool calls). The designs disagree on **who renders**:
Python HTML fragments (designs A, B, C) or a compiled Preact client fed with JSON (D), and on how
hard to push for in-Claude rendering now. The spikes narrowed it: HTML over an app-only tool works
in a host shell, Milkdown cannot round-trip a note, and no Claude surface has rendered an a2kay app
yet. Decided (§0): design B — Python renders transport-neutral HTML through one dispatcher, served
to the browser over HTTP and to an MCP App through an app-only tool; C's ontology-driven widgets for
read and edit; page data from an additive projection on `entity.read`; entities (not files) editable
in the first milestone. Open: whether the small client is an htmx extension or our own JS (D1a).

## 2. Agreed core

A, B, C, the guardrails, the spikes and the council agree; D differs only where F1 says:

- **Mount, not custom routes.** Parent Starlette app: `Mount("/ui", ui_app)` + `Mount("/", token-gated MCP app)`,
  lifespan adopted from the MCP app so start/stop order holds; `/mcp/` URLs unchanged (stack §1a).
- **Verbs only.** The UI never touches stores, services or files; an import-linter contract enforces it.
- **Principal `ui`.** Every render enters one call context with principal `ui`, read-only for reads. Today an
  un-entered read is audited as `cli` (`resolve_call`), which is wrong (A §1, B I2, guardrails §2).
- **The frozen twelve stay frozen** — `tests/mcp/test_mcp_surface_invariant.py` pins the 12 model-visible tools.
- **Markdown:** server resolves wikilinks with any-markdown `replace_wikilinks` (same code-span rules as the
  indexer); markdown-it-py with `html: False`; `Markup` only in `markdown.py`.
- **Python views use htpy, not Jinja2** — pyrefly sees view parameters (A §3, guardrails).
- **Totality.** Any type, field shape or malformed value renders; a hole is a visible chip, never a 500.
- **No inline behaviour:** no `<script>` bodies or `on*`/`hx-on` attributes; behaviour keyed on `data-*`.
  This is the zero-cost hedge that keeps the MCP App path open.
- **Information architecture:** Notion/Confluence drill-down, not a file tree. Entity page = properties,
  body, typed **Relations** (grouped by edge name, out and in), then **Mentions** as a weaker tier
  (kb-navigation-ux §2, §4). Local graph later; global graph low value. Static-site and existing OSS
  readers were rejected: they flatten typed edges.
- **Localhost, no auth now;** OAuth2 proxy later. Keep the Host/Origin check (DNS rebinding).

**Q5 — sidebar, recommended: the `contained_in` tree.** Containers as a tree, children grouped by type
with counts, flat per-type lists for root kinds, breadcrumbs from the same chain (kb-navigation-ux §3;
C derives it from `placement`/`children`). "Any relation" has no single parent, so it cannot form a tree.

## 3. The forks

### F1 — who renders, and how much to invest in in-Claude rendering now

- **Options.** A: `render(view) -> fragment`, htmx in the browser. B: A plus a **dispatcher** (one
  in-process entry taking an href) serving both browser and an MCP App from day one, with a byte-equality
  test. C: not a gateway — `layout_for(EntityType)` derives page, sidebar place and facets from the ontology;
  a dozen widgets cover the closed field grammar; optional `TypeView` per-type override. D: one Preact + TS
  bundle served at `/ui/` and as `ui://`, talking only through app-only JSON tools.
- **Evidence.** mcp-apps spike: HTML over an app-only tool renders and navigates in a localhost host shell
  (~40 inline JS lines); Claude Desktop not tried. D §8: D costs ~1.8k TS lines, ~105 kB gz always-loaded
  JS, and Node as a prerequisite of `make check`; D's own verdict flips to the Python path when in-Claude is
  a bonus. prototype: Python page p50 23 ms — speed is no reason to move rendering to the client.
- **What in-host should be.** Not a browser: Claude guidelines discourage drill-down inline (mcp-apps §2),
  and Claude already reads entities through `kay://entity` resources. The right in-host product is an
  **inline card of one entity**.
- ~~Recommend: A's single render entry + C's `layout_for`/widgets, browser only.~~
- **Decided (D1): B's dispatcher + C's `layout_for`/widgets.** One in-process entry `render(href) -> Fragment`
  and later `act(action) -> Fragment`; the browser reaches it over `/ui/{view}`, the MCP App through one
  app-only tool (`ui_render`). Edits from the MCP App call the existing `entity_update` tool — it is already
  callable by apps (default visibility is model + app), so editing adds no new tool. D (Preact) stays the
  fallback only if the htmx/own-JS client cannot carry the editor inside the sandbox.
- **Still gated:** the transport is built and tested in v1 (byte-equality test across both); *shipping* the
  `ui://` resource to Claude waits on the Desktop checklist (§5).

### F2 — htmx or ~80 lines of own neutral JS

- **Evidence.** `hx-*` is inert in an MCP App sandbox (mcp-apps §5), which is B's reason for own JS. But
  that consumer is unverified, and own JS has no test harness. htmx 4: ~16 kB gz, morph built in, 4.0.0 is
  five weeks old (stack §2) — pin it; htmx 2 + idiomorph is the fallback.
- ~~Recommend: htmx 4~~ (the council's pick assumed browser only; D1 makes the sandbox a real consumer).
- **Open (D1a): probe first.** If an htmx extension can route `hx-get`/`hx-post` through `callServerTool` and
  swap the returned HTML inside the sandbox (headless-tested on `spike/htmx-over-tools`), use htmx in both
  transports. If not, B's ~80 lines of own JS over neutral `data-*` attributes, with `load(href)` per transport.
- **Probe result (branch `spike/htmx-over-tools`, headless Chrome in the spike host shell, not Claude):**
  htmx 4.0.0 — yes. Its request path calls `ctx.fetch` (src/htmx.js v4.0.0 L576-581); a 30-line extension
  sets it to a function that calls `callServerTool` and returns a `Response`, so target, swap, OOB, hx-sync,
  indicators and events all still work. hx-get navigation and hx-post to `entity_update` passed. No eval
  needed (avoid `hx-on`, `js:`, `[filter]`). htmx 2.0.11 — partly (cancel + `htmx.swap`, loses indicators
  and sync). **Caveat:** a sandbox without `allow-forms` blocks native form submit before htmx sees it;
  workaround `hx-post` on a `type="button"` (loses Enter-to-submit). Whether Claude grants `allow-forms` is
  unknown — add to the Desktop checklist. Config: `history:false`; use the URL pathname only.
  **Decided (owner, 2026-10-04): htmx 4 + this extension; the age of 4.0.0 is accepted.** The browser keeps
  plain HTTP; only the MCP App loads the extension.
- **First paint and forms (branch `spike/apps-idiom`, headless; Desktop checklist not run):**
  - First paint comes from the result of the tool the model called: HTML in result `_meta["a2kay/html"]`,
    `content` a one-line summary, no `structuredContent`. Measured in Claude Code: `_meta` never reached the
    model; `structuredContent` *replaced* `content` in the model's view — so HTML there would cost agent tokens.
    Hosts drop fields (Desktop strips `structuredContent`, ext-apps #696; ChatGPT/Cursor/basic-host strip
    `_meta`, #380/#646), so the app falls back `_meta` → `structuredContent.html` → one app-only render call.
    App-only render tools remain for in-app navigation only.
  - `allow-forms`: the spec fixes only the outer proxy iframe; no Anthropic source states it for the app
    iframe. Without it, native submit, Enter, `requestSubmit()` and `<form hx-post>` all do nothing.
    **Form pattern for every transport:** `<button type="button" data-enter-default hx-post=…>` inside the form
    (htmx sends the form's fields), one shell `keydown` listener turning Enter into `preventDefault()` +
    click, and a document `submit` listener that prevents default. Never `type=submit`, `<form hx-post>` or
    `requestSubmit()`. Works with and without `allow-forms`.

### F3 — page data: additive projection on `entity.read`, a hidden view verb, or compose many verbs

- **Evidence.** prototype: 16–28 audited verb calls per page. Gaps: no resolve verb (called `graph.resolve`
  on the store); `query` returns titles without edge names, `walk`/`backlinks` the reverse (N+1 title
  lookups); `read.frontmatter` mixes fields with meta and returns raw `[[type/id|name]]` strings;
  `query(backlinks_of=)` cannot filter by edge type; no ancestors verb. kb-navigation-ux §6 names the same
  "typed, titled neighbourhood" gap. The data already exists in the store: node titles, and
  `EdgeRow.edge_type`/`origin` (`wire/models.py`).
- **Options.** (a) compose per view; (b) a hidden `ui`-surface `entity_view` verb (D's `ui_entity_page`);
  (c) extend `EntityRead` additively — `relations: list[{direction, edge_type, origin, uri, type, title}]`,
  typed fields, breadcrumb — or behind an `include=` flag, built in `routers/entity.py` next to `meta_envelope`.
- **Recommend: (c)** (changed from (b)). Agent and browser get the same data model — that is what
  "consistency across surfaces" should mean. Keeps the frozen twelve's names, stays additive (old fields
  untouched), and may remove the need for a hidden `ui` surface at all. One read per page instead of 16–28.

### F4 — live updates: SSE or poll

- **Evidence.** uvicorn drains connections before lifespan shutdown, so SSE needs a `uvicorn.Server`
  subclass with `handle_exit` plus a held-stream shutdown test (guardrails §6). A poll on a
  `changes(after_seq)` ring buffer every ~3 s has no shutdown trap and also works in a host (D §4).
- **Recommend: poll for v1** (htmx `every 3s`), SSE later if latency matters; if SSE is picked, the shutdown
  test is mandatory. Either way: ontology type writes publish no ChangeEvent today, so a new type will not
  refresh the sidebar — add one.

### F5 — app-only tools on `/mcp` (visibility `["app"]`) or absent

- **Contradiction.** Guardrails §2: UI verbs absent from `tools/list`. D §3: a host can only call tools on
  the server it connected to, so they must be present, marked **app-only** (`_meta.ui.visibility: ["app"]`,
  hidden from the model by the host).
- **Evidence.** mcp-apps spike: app-only tools stay in `tools/list` (filtering is the host's job); the stdio
  proxy (`a2kay bridge` shape) does not forward the host's UI extension, so `client_supports_extension`
  filtering is dead on that route; Claude Code CLI ignores visibility.
- **Recommend (revised for D1):** present, app-only. The browser path calls the dispatcher in-process; the
  MCP App path needs `ui_render` on `/mcp` with visibility `["app"]`, registered outside the routers so the
  frozen twelve stay twelve; accept that non-Apps clients list it (harmless description); a test pins its
  visibility. Edits reuse `entity_update` — no app-only write tool.

### F6 — editor

- **Evidence (editor spike, 8 notes, load → save unchanged).** Textarea + server preview: byte-exact,
  0 kB JS, ~0.5 day (emit a newline after `<textarea>`, restore the file's line ending before hashing, refuse
  mixed endings). CodeMirror 6 `cm-lean`: 8/8 byte-exact with `lineSeparator` + `sliceDoc()`, one esbuild
  file, 105 kB gz, ~1–2 days. Milkdown: 0/8 byte-exact; 85 changed lines even tuned and with a hand-written
  wikilink node; a wikilink in a table adds a column; callouts and managed regions break.
- **Decided (D2): edit the entity, never the file.** The UI shows and edits what `entity.read` returns —
  typed fields and a body — and saves with one `entity.update(type, id, version, frontmatter=<changed
  fields>, body=…)`. The server writes the storage-level Markdown (YAML, path, line endings); none of it
  reaches the browser. Byte-exact file round-trip stops being the editor's problem; what remains is "a
  body sent back unchanged equals the stored body", which the server checks.
- **Fields — decided (owner, 2026-10-05): (a) the form**, after clicking through `mock/edit.html`.
  Widgets come from the type's field definitions on every request, so an ontology change shows up in the form
  without UI code. Enum → dropdown from the enum values; link → picker searching only the target type;
  list/tags → chip input with suggestions from values already used in the vault. Options were:
  - (a) **a form built from the ontology** (C `Widget.edit` per field kind; link fields as an entity picker
    fed by search, stored by the server as refs). Same widgets as the read view, so read and edit cannot drift.
  - (b) fields read-only in the UI; only agents change them. Simplest, but then the UI is not an editor.
  - (c) **Markdown as a bridge**: an editable text (a properties block + the body) that the server parses into
    `entity.update`. Familiar, but it is frontmatter again under another name — the user must know a syntax
    and the server a second parser. Possible later as a power/agent mode.
- **Body:** Markdown is the entity's content format, not its storage, so the body editor is Markdown-native:
  textarea first, CodeMirror `cm-lean` next (105 kB gz, syntax marks shown only on the line being edited,
  `[[` autocomplete from search). Milkdown rejected (0/8 notes survived a save without edits).
- **In the MCP App:** the same form and editor, inlined in the `ui://` page; save calls `entity_update`, then
  `ui_render` for the new fragment. CodeMirror injects styles at runtime — allowed by the MCP Apps default
  CSP (`style-src 'unsafe-inline'`, editor spike).
- `version` always carried; a conflict re-renders the form with the server's current values.

### Minor forks

- **CSS:** ~300 lines of hand-written CSS on the MCP host variable names (`--color-background-*`, `--font-sans`)
  instead of the Tailwind binary + drift check. Same look in a host later, no binary now.
- **Missing widget:** C raises at import, which the architecture doc rejects; use `assert_never` + a grammar test.

## 4. Council review

Adversarial peer review of all designs, spikes and this draft. Verdicts:

- **Winner:** C's ontology-driven widgets on A's single render entry, htmx 4 kept. B's own JS rejected (real
  cost for an unverified consumer). No Node in `make check`.
- **In-Claude rendering:** not worth it today. Hedge only (`data-*`, no inline script). Gate MCP App work on
  a 1-hour Claude Desktop + `a2kay bridge` check. In-host product = one-entity inline card.
- **First change = projection, additive to `EntityRead`** (F3 (c)).
- **Cold search 12–40 s:** warm the index in the lifespan; Cmd-K defaults to lex mode.
- **Guardrails, essential for v1:** verbs-only import contract; totality over the ontology incl. malformed
  values + `assert_never` on field kinds; link crawler; markdown `html: False` with `Markup` confined to
  `markdown.py`; SSE shutdown test (if SSE); surface freeze; path-leak check.
- **Guardrails, overkill for v1:** Tailwind binary + css-check, vendor sha256 manifest, CSP header test,
  spec-coverage markers, byte-equality across transports, html5lib strict parse, `/ui` literal AST test,
  `[web]` optional extra. Add them when usage proves the UI.
- **Biggest 3-month risk:** scaffolding eats the budget before any page is used daily. Read-only alone will
  not replace Obsidian.

**Where it disagreed with the first draft, and what changed:**

| topic | first draft | council | now |
|---|---|---|---|
| gateway | B dispatcher, two transports | A single render entry | **B — owner (D1): editing inside MCP Apps is a goal** |
| client JS | own ~80 lines | htmx 4 | **open — htmx-over-tools probe decides (D1a)** |
| page data | hidden `entity_view` verb | additive `EntityRead` / `include=` | additive (same model for agents) |
| guardrails | adopt all | essential set only | essential set only |
| CSS | either | hand CSS | hand CSS |
| v1 scope | read-only (owner's stated v1) | + textarea edit, a week of daily use | **entity editing in v1 — owner (D2)** |
| live updates | poll | lists SSE shutdown test | poll kept; SSE test only if SSE is chosen |

## 5. Recommended first milestone and order

Milestone: entity page + sidebar tree + search + **textarea edit**, used daily for a week before more
scaffolding. One OpenSpec change per line; capability names follow guardrails §7 where they exist.

1. `entity-read-relations` — additive projection on `EntityRead` (F3 (c)): relations with edge type, origin,
   title; typed fields with links as refs; breadcrumb chain. Old fields untouched (model-facing contract).
2. `ui-call-principal` — the UI enters `Call(principal="ui", read_only=…)`; audit rows say `ui`.
3. `search-cold-start` — warm the index in the lifespan; lex default for Cmd-K; results carry `node_uri`
   and title (today chunks return null `node_uri`, no title).
4. `ontology-change-events` — type register/update publishes a ChangeEvent.
5. `web-ui-shell` — parent mount, `/ui` static, vendored htmx 4, hand CSS, Host/Origin check, essential guardrails.
6. `web-ui-views` + `web-ui-markdown` — entity page via `layout_for`/widgets; wikilinks; crawler, totality.
7. `web-ui-search` — `<dialog>` palette (Cmd-K) and results with type facets.
8. `web-ui-sidebar` — `contained_in` tree with per-type groups and counts (Q5).
9. `web-ui-edit` — entity edit (D2): field form from ontology widgets + Markdown body (textarea, then
   CodeMirror), one `entity.update` with `version`; no file, YAML or path in the browser (F6).
10. `web-ui-live` — `changes(after_seq)` poll (F4).
11. `web-ui-app-transport` — `ui_render` app-only tool + the `ui://` shell + byte-equality test across
    transports (D1); built and tested in v1, shipped to Claude only after the gate below. Which client
    (htmx extension or own JS) is decided by the D1a probe before step 5.

After the week of use: remaining verb gaps on demand (resolve verb, `backlinks_of` edge filter, ancestors —
partly covered by step 1); deferred guardrails; journal, inbox, local graph, CodeMirror, review queues
(journal and review need `graph.query` sort/range/absence — kb-navigation-ux §6). Independent bug fix, any
time: `_expose` in `routers/_base.py` silently drops unknown surface names (task exists); it matters only
if a hidden `ui` surface is still needed.

**Gated: shipping step 11 to Claude.** Gate = the mcp-apps spike's Claude Desktop checklist (~1 hour):
(a) stdio direct — Desktop issues `resources/read ui://…`, the card renders, app-only tools are not offered
to the model; (b) the same through `a2kay bridge`. No `resources/read` in `~/Library/Logs/Claude/mcp*.log`
= no stdio app support in that build; read + blank card = CSP or the ~400 KB inlined resource.

## 6. Risks and unknowns

| risk / unknown | resolves it |
|---|---|
| Scaffolding eats the budget before daily use | milestone gate: a week of daily use before deferred guardrails |
| Read-only UI does not replace Obsidian | textarea edit in the first milestone |
| `EntityRead` growth bloats agent reads | `include=` flag, or measure token cost on the frozen twelve |
| In-Claude rendering unverified; localhost HTTP renders on no Claude surface (user reports) | Desktop checklist, stdio then bridge |
| Bridge hides the host's UI extension from the server | bridge copies host extensions upstream, or never branch on it |
| ext-apps churn (1.x → 2.x in 7 months); `mcp` held <2 by FastMCP 3.4.4 | pin; upgrade FastMCP before relying on in-host rendering |
| htmx 4.0.0 young | pin and vendor; behaviour in `data-*` keeps a fallback to htmx 2 contained |
| Audit volume: 16–28 rows per page view | step 1 → ~1 row; decide whether `ui` reads are audited or sampled |
| Cold first search 12–40 s | `search-cold-start`; measure after |
| Sidebar stale after a new type | `ontology-change-events` |
| C's uniform pages look generic for body-first types | `TypeView` overrides where earned |
| Editor: mixed line endings cannot round-trip | refuse to save, or normalize on purpose |

## 7. Index

- `docs/research/web-ui-stack.md` (stack §) — mount, htmx, Tailwind, htpy, markdown, graph libs, editors, SSE.
- `docs/research/mcp-apps-as-web-ui.md` (mcp-apps §) — MCP Apps protocol, host support, FastMCP, spikes.
- `docs/research/kb-navigation-ux.md` — pattern matrix, link tiers → UI, wireframes, missing verbs.
- `design-a-minimal.md` — `render(view)` / `act(action)`, View classes as their own path codec.
- `design-b-transports.md` — one dispatcher, href codec, two transports, own neutral JS, byte-equality test.
- `design-c-ontology-driven.md` — `layout_for(EntityType)`, closed widget set, `TypeView` overrides.
- `design-d-client-bundle.md` — Preact + TS bundle, JSON `ui_*` tools, polling, head-to-head table.
- `guardrails.md` — import contracts, page invariants, crawler, CSP, vendor manifest, SSE shutdown, spec map.
- Branch `spike/mcp-apps`, `spike/mcp_apps/FINDINGS.md` — HTML-over-tools and Preact in a host shell;
  proxy keeps `_meta.ui`; Claude Desktop checklist.
- Branch `spike/editor`, `spike/editor/FINDINGS.md` — textarea / CodeMirror / Milkdown round-trip and sizes.
- Branch `prototype/web-ui`, `prototype/web_ui_proto.py` — throwaway reader, three layouts, fictional
  vault; timings and verb gaps in its commit message.
