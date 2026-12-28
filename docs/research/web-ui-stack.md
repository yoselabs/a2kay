# Research record — web UI stack (read-only first, editing later)

One research pass, 2026-10-04, to pick the stack for a thin web UI served by the **same**
`a2kay serve` process and calling the **same** verb layer. Hard constraints: no separate
React/Node app, no JS build step if avoidable, small bill of materials, modern UX (fast nav,
command palette, backlinks, graph, live update, later an editor). Added mid-pass: the same
views may also run as **MCP Apps** (sandboxed iframe, strict CSP) — the MCP Apps mechanism
itself is covered in `docs/research/mcp-apps-as-web-ui.md`; here only "does this library
survive that sandbox". Also added: the user's model is closer to **Notion/Confluence**
(entity-relationship drill-down, rich editing) than Obsidian.

Versions and sizes below were measured on this date: npm registry / GitHub releases API /
PyPI JSON for versions; `gzip -9` over the jsDelivr / esm.sh dist file for sizes.

## Convergent conclusion

- **Server-rendered HTML from Python, hypermedia on the client.** Jinja2 (or htpy) renders
  pages and fragments in-process from router calls; htmx 4 swaps them; one SSE stream fed
  by `ChangeEventBus` tells open tabs what changed. No REST layer, no JSON API, no SPA.
- **Mount, don't `custom_route`.** A parent Starlette app with two mounts: `/mcp` (today's
  token-gated FastMCP app) and `/ui` (new, cookie-gated). The parent adopts FastMCP's
  lifespan so services + spoke keep their Invariant-D order.
- **Markdown → HTML with the markdown-it-py already in the tree**, wikilinks rewritten by
  `any_markdown.Markdown.replace_wikilinks` *before* render so the page and the index agree.
- **CSS: Tailwind v4 standalone (pinned) + typography, output committed** (~5 kB gz measured).
  Hand-written CSS with custom properties is the zero-tool fallback.
- **Everything vendored, nothing from a CDN at runtime, no `eval` on our paths** — this is
  what makes the same fragments usable inside an MCP App sandbox.
- **Editor is a two-step decision**: CodeMirror 6 for the Markdown-source editor (first);
  a ProseMirror-family editor (Milkdown) only if the Notion-style rich editor is really
  wanted — both need a one-time bundling step, which is the one place "no build" breaks.

---

## 1. In-repo facts

### (a) How `serve` builds its ASGI app; where plain HTTP routes go

- `serve()` → `build_serve_server()` → `build_agent_http_app(server, token)` =
  `ServerTokenMiddleware(server.http_app(path=MCP_PATH), token)` → `uvicorn.run(...)`.
  (`src/a2kay/serve.py`, `serve` and `build_agent_http_app`.)
- The serve **lifespan** (spoke, job-trigger, fs-watcher, sweep, history sync, then DuckDB
  close — Invariant D) is the FastMCP server's lifespan and rides `http_app`.
- Options for adding routes:
  - **`@server.custom_route(path, methods)`** — FastMCP 3.4.4 appends a Starlette `Route`
    to `_additional_http_routes`, which `http_app()` includes
    (`fastmcp/server/mixins/transport.py`). Limits: a `Route`, not a `Mount` (no
    `StaticFiles`, no sub-app); and it sits **inside** `ServerTokenMiddleware`, so every UI
    GET from a browser would 401.
  - **Parent Starlette with two Mounts (recommended).** `http_app()` returns
    `StarletteWithLifespan`, whose `.lifespan` property exposes the router's lifespan
    context (`fastmcp/server/http.py`, `class StarletteWithLifespan`). Starlette does not
    run a mounted sub-app's lifespan, so the parent must be
    `Starlette(routes=[Mount("/ui", ui_app), Mount("/", token_gated_mcp)], lifespan=mcp_app.lifespan)`.
    `MCP_PATH` is `"/mcp/"` (`transport/endpoint.py`) and is registered *inside* the MCP
    app, so mounting that app at `/` (last, after `/ui`) keeps every client URL unchanged.
  - Sources: [FastMCP custom routes](https://gofastmcp.com/deployment/http#custom-routes) ·
    [Starlette routing / Mount](https://www.starlette.io/routing/#submounting-routes) ·
    [Starlette lifespan](https://www.starlette.io/lifespan/) — fastmcp 3.4.4, starlette 1.3.1, uvicorn 0.51.0 per `uv.lock`.

### (b) What the "api" surface actually exposes

- **Not REST, not one JSON endpoint per verb.** `api` is a second FastMCP server
  (`build_internal_server`, `src/a2kay/mcp/server.py`) carrying the wider verb set, bound
  on an ephemeral loopback port, gated by per-lease tokens (`LeaseTokenMiddleware`), with
  `json_response=True`. It exists for spawned job subprocesses; it speaks MCP JSON-RPC.
- **The UI does not need HTTP to reach verbs.** A UI handler holds `Components` and calls
  routers in-process: `await c.entity_router.read(type_=..., id_=...)`,
  `c.graph_router.backlinks(...)`, `c.search_router.search(...)`. Same single-writer core,
  same `@audited` path.
- Integration fact: `@audited` and `publish_change` read `current_call()`
  (`src/a2kay/core/calls/call_context.py`); principals today are `mcp:<client>`, `job:<name>`,
  `cli`. A UI handler must enter a call context (e.g. principal `ui`) or audit rows and
  change events arrive with `principal=None`.

### (c) Auth and what a browser needs

- `ServerTokenMiddleware` (`src/a2kay/transport/server_token.py`) requires header
  `X-A2kay-Token` on **every** HTTP request; token is a stable per-instance secret in a
  0600 file. `host_origin_protection` is the second gate on the MCP app.
- A browser cannot attach a custom header to a navigation, `<a href>`, form post, or
  `EventSource`. So `/ui` needs its own gate:
  - `a2kay ui` (CLI) opens `http://127.0.0.1:<port>/ui/login?t=<token>`; the handler
    compares, sets an `HttpOnly; SameSite=Strict; Path=/ui` cookie holding a **derived**
    session value (not the raw token), and redirects to drop the token from the URL bar
    and history.
  - Check `Host`/`Origin` on `/ui` the same way (DNS rebinding); reject non-loopback
    `Host` unless the bind is deliberately non-loopback.
  - Writes: `SameSite=Strict` plus an `Origin` check covers CSRF for a loopback app; no
    token-in-form needed.
- Sources: [MDN EventSource (no custom headers)](https://developer.mozilla.org/en-US/docs/Web/API/EventSource/EventSource) ·
  [MDN Set-Cookie SameSite](https://developer.mozilla.org/en-US/docs/Web/HTTP/Headers/Set-Cookie#samesitesamesite-value).

### (d) ChangeEventBus → SSE

- `ChangeEventBus` (`src/a2kay/core/events.py`): in-process, **synchronous** publish,
  strong-ref subscribers, `subscribe()` returns an unsubscribe handle, `subscribed()` is the
  scoped spelling. Events carry `type_`, `id`, `uri`, `op`, `old_uri`, `at`, `principal`.
- Producers: entity verbs (`routers/entity.py`, on the event loop) and the fs-watcher's
  reconcile path (`services/watcher.py`) — so out-of-band edits in another editor also
  publish. That is exactly the "live update on vault change" feed.
- Bridge: per SSE connection, `bus.subscribed(cb)` where `cb` does
  `loop.call_soon_threadsafe(queue.put_nowait, event)` (thread-safe even if a future
  publisher runs under `to_thread`); the response generator drains the queue and emits
  `event: changed\ndata: <uri>`; the page decides what to refetch. Bounded queue, drop on
  overflow and emit a "resync" event.
- **Use a plain `StreamingResponse(media_type="text/event-stream")`, not sse-starlette.**
  The repo deliberately removed sse-starlette (`pyproject.toml` comment on
  `async-scope[asgi]`); async-scope documents that sse-starlette's process-global
  `AppStatus.should_exit` poisons the next serve, and that a graceful shutdown waits
  forever on an open SSE stream. `serve.py` uses bare `uvicorn.run`, so the second trap
  is **live** the moment a tab holds `/ui/events` open: the generator must also wait on a
  shutdown event set from the lifespan's teardown, and/or uvicorn
  `timeout_graceful_shutdown` must be set.
- Sources: [Starlette StreamingResponse](https://www.starlette.io/responses/#streamingresponse) ·
  [uvicorn settings: timeout_graceful_shutdown](https://www.uvicorn.org/settings/#timeouts) ·
  [WHATWG SSE](https://html.spec.whatwg.org/multipage/server-sent-events.html) ·
  async-scope README (installed `async_scope-*.dist-info/METADATA`).

### (e) `any-markdown` and `convert-md` — is there a renderer?

- **any-markdown 0.1.0** (shelf, tag `any-markdown-v0.1.0`): parses with
  `MarkdownIt("commonmark")`, exposes `Markdown.wikilinks`, `code_spans`, `is_code`,
  `replace_wikilinks(repl)`, `parse_one`, `WikiLink(anchor, name, span)`. **Parse and
  rewrite only — no HTML rendering.** But it pulls **markdown-it-py 4.2.0**, which renders.
- **convert-md 0.10.0**: other formats → Markdown (docx/pdf/pptx/xlsx engines, and
  HTML → MD in `convert_md/html.py` via trafilatura/html2text). Wrong direction for a UI.
- No Markdown → HTML path exists anywhere in `src/a2kay`.
- Link resolution to reuse: `RefResolver.resolve(link_text, source_type) -> (uri | None, candidates)`
  (`services/validation.py`, implemented by GraphStore) and `wikilink_anchor` /
  `emit_ref` (`services/graph_edge_rules.py`). The indexer already stores each mention's
  `source_span`, so a renderer could also read resolved targets from stored edges instead
  of re-resolving.

### (f) Is Jinja2 already a dependency?

- Yes, **jinja2 3.1.6** + markupsafe 3.0.3 are in `uv.lock`, but only via
  `torch → anyembed`. Fragile transitive: if the UI uses Jinja2, declare it directly.
- Also already present transitively: starlette 1.3.1, python-multipart 0.0.32 (form
  parsing), markdown-it-py 4.2.0, beautifulsoup4.

---

## 2. Hypermedia client

| Lib | Version (date) | gz | SSE | Morph | Needs `unsafe-eval`? | Notes |
|---|---|---|---|---|---|---|
| **htmx 4** | 4.0.0 (2026-08-28; npm tag `next`) | 13.1 kB core + 2.5 kB `hx-sse` | ext `hx-sse` | **built in** (`innerMorph`/`outerMorph`) | only for `hx-on:` / `js:` values; `hx-csp` ext adds nonce-based safe eval | fetch()-based; explicit `:inherited`; 4xx/5xx now swap |
| htmx 2 | 2.0.11 (2026-09-22; npm `latest`) | 16.9 kB + 1.1 kB sse ext + 3.8 kB idiomorph-ext | ext | via idiomorph ext | same as above | mature; migration to 4 is a breaking step |
| Datastar | v1.0.4 (2026-09-21, GitHub; npm stuck at 1.0.0-beta.11 2025-03) | 13.4 kB | core; every action can answer SSE | core | **yes by default** (`Function()`); nonce "CSP mode" avoids it | signals + attributes; Python SDK datastar-py 1.0.3 |
| Alpine.js | 3.17.4 (2026-09-21) | 19.9 kB | no | no (plugin) | **yes** (AsyncFunction); `@alpinejs/csp` build restricts expressions | client state, not server swaps — complement, not alternative |
| Unpoly | 3.14.3 (2026-05-04) | 58.9 kB + 1.1 kB css | no native | no | no | layers/modals/history built in; heaviest |

- **Fit, read-mostly + live updates + later forms:** htmx 4. Boost/partial nav for fast
  page changes, `outerMorph` keeps scroll/focus when an SSE "changed" ping triggers a
  refetch of the open note, plain forms for later edits. Datastar is the closest rival
  (SSE-native) but makes every interaction a signal/expression and needs eval or nonce
  plumbing. Alpine is not needed for v1; if a widget needs client state, write a small ES
  module.
- **htmx 4 vs 2:** greenfield + morph needed → 4 (one file instead of three, smaller).
  The only argument for 2 is maturity — 4.0.0 is five weeks old and npm still marks 2 as
  `latest`.
- **MCP Apps fit:** in a sandboxed iframe there is no server to `GET` — data arrives as
  tool results. htmx's request model therefore does not apply there; what carries over is
  the **server-rendered HTML fragment** (inject it, then run the same small ES modules).
  So keep behaviour in vendored ES modules keyed off `data-*` attributes, not in
  `hx-on:` scripts. htmx/Datastar/Unpoly: usable in the sandbox only for local swaps;
  Alpine: CSP build only.
- Sources: [htmx releases](https://github.com/bigskysoftware/htmx/releases) ·
  [htmx 4 changes](https://four.htmx.org/htmx-4/) · [htmx 4 docs: morph swaps](https://four.htmx.org/docs/) ·
  [htmx.org npm dist-tags](https://registry.npmjs.org/htmx.org) ·
  [hx-csp source](https://cdn.jsdelivr.net/npm/htmx.org@4.0.0/dist/ext/hx-csp.js) ·
  [idiomorph releases](https://github.com/bigskysoftware/idiomorph/releases) (0.8.0, 2026-09-05) ·
  [Datastar releases](https://github.com/starfederation/datastar/releases) ·
  [Datastar getting started](https://data-star.dev/guide/getting_started) ·
  [Datastar security / CSP](https://data-star.dev/reference/security) ·
  [datastar-py on PyPI](https://pypi.org/project/datastar-py/) ·
  [Alpine releases](https://github.com/alpinejs/alpine/releases) · [Alpine CSP build](https://alpinejs.dev/advanced/csp) ·
  [unpoly on npm](https://www.npmjs.com/package/unpoly).

## 3. Styling

- **Tailwind v4 standalone CLI** — v4.3.3 (2026-07-16). Single executable per platform
  (macos-arm64 ≈ 80 MB, linux-x64 ≈ 112 MB), no Node. The standalone build bundles
  `@tailwindcss/typography`, `forms`, `aspect-ratio`, so `@plugin "@tailwindcss/typography"`
  works with no npm (`packages/@tailwindcss-standalone/src/index.ts` at tag v4.3.3).
  v4 config is CSS-first: `@import "tailwindcss"; @source "...";`.
- **pytailwindcss 0.3.1** (2026-06-12): a wheel with **no** binary inside; on first run it
  downloads the executable from GitHub releases, and defaults to `TAILWINDCSS_VERSION=latest`
  (`pytailwindcss/utils.py`). So: network at build time and non-reproducible unless pinned.
  Use it as a dev-group dep with `TAILWINDCSS_VERSION=v4.3.3` set in the Makefile, or skip
  the wheel and fetch the pinned binary in `make bootstrap`.
- **Measured:** sample three-pane page + palette dialog + `prose` article, v4.3.3
  `--minify`: **24.2 kB raw / 4.6 kB gz**, built in 80 ms. Committing the generated CSS
  costs one small file and a "regenerate" target; add a `make check` step that rebuilds
  and diffs so a template class change without a rebuild fails the gate.
- **Alternatives:** Pico 2.1.1 (2025-03-15; 11.6 kB gz, classless 10.3 kB) — fast start,
  but styles bare elements and fights a three-pane app layout; Open Props 1.7.23
  (2026-01-31; 7.7 kB gz) — tokens only, pairs with hand-written CSS.
- **Recommendation:** Tailwind v4 standalone, pinned, output committed. Reason: `prose`
  solves Markdown typography in one class, dark mode is free, and the generated file is
  smaller than Pico. Fallback if no binary is wanted at all: ~300 lines of hand-written CSS
  with custom properties (+ optionally Open Props tokens).
- **MCP Apps fit:** a static CSS file inlines fine; no runtime JS.
- Sources: [Tailwind CLI install (standalone executable)](https://tailwindcss.com/docs/installation/tailwind-cli) ·
  [Tailwind releases](https://github.com/tailwindlabs/tailwindcss/releases) ·
  [Standalone CLI blog](https://tailwindcss.com/blog/standalone-cli) ·
  [standalone plugin bundling](https://github.com/tailwindlabs/tailwindcss/blob/v4.3.3/packages/%40tailwindcss-standalone/src/index.ts) ·
  [pytailwindcss](https://github.com/timonweb/pytailwindcss) / [PyPI](https://pypi.org/project/pytailwindcss/) ·
  [Pico](https://github.com/picocss/pico/releases) · [Open Props](https://www.npmjs.com/package/open-props).

## 4. Server templating

| Option | Version (date) | Deps | Type-check | Notes |
|---|---|---|---|---|
| **Jinja2** | 3.1.6 (2025-03-05) | markupsafe | templates are untyped strings; context is `dict[str, Any]` | ubiquitous; `StrictUndefined` + autoescape; already in lock (transitively) |
| **htpy** | 26.5.1 (2026-05-22) | markupsafe | **typed** elements, `Renderable` protocol, designed for mypy/pyright | HTML as Python expressions; `iter_chunks()` streaming; `__html__` so it embeds in Jinja |
| JinjaX | 0.66 (2026-09-08) | jinja2, markupsafe | as Jinja | component layer on Jinja; adds a concept, little gain here |
| FastHTML | 0.14.13 (2026-09-03) | 15 deps incl. uvicorn[standard], httpx2, oauthlib, bs4 | own FT objects | **its own app framework** — wants to own the Starlette app and routes; conflicts with FastMCP owning `serve`; heavy |

- **Testability:** both Jinja2 and htpy render to strings, so tests assert on HTML (parse
  with bs4, already in the tree). htpy adds checker coverage of the view layer; pyrefly
  will see htpy components as ordinary functions — a real gain in a repo that runs pyrefly
  with `unknown-*` checks on.
- **Recommendation:** **htpy** if the team prefers checker-visible views (Pluie, below, is
  the same idea in Go); **Jinja2** if templates should be editable by non-Python
  contributors or reused as MCP App resources. Either is one small dep. Not FastHTML.
- **MCP Apps fit:** both produce plain HTML strings — the same function can answer a
  `/ui` page, an htmx fragment, or a tool result destined for an MCP App.
- Sources: [Jinja2 PyPI](https://pypi.org/project/Jinja2/) · [htpy static typing](https://htpy.dev/static-typing/) ·
  [htpy repo](https://github.com/pelme/htpy) · [JinjaX](https://jinjax.scaletti.dev/) ·
  [python-fasthtml PyPI](https://pypi.org/project/python-fasthtml/) · [FastHTML docs](https://www.fastht.ml/docs/).

## 5. Markdown → HTML

- **markdown-it-py 4.2.0** (2026-05-07) — already installed (via any-markdown and rich),
  CommonMark-compliant, same parser the indexer uses, so "what is code" is decided the
  same way on screen and in the index.
- **mdit-py-plugins 0.6.1** (2026-05-13), deps: markdown-it-py only. Ships `front_matter`,
  `footnote`, `tasklists`, `dollarmath`/`texmath`, `admon`, `anchors`, `deflist`,
  `container`, `attrs`. **No wikilinks plugin** (package contents listed from the wheel).
- **mistune 3.3.4** (2026-07-22): fast, has footnotes/task_lists/math plugins, also no
  wikilinks — and a second parser that may disagree with the indexer's. Reject.
- **Wikilink hook points:**
  1. **Pre-pass (recommended):** `Markdown(body).replace_wikilinks(fn)` where `fn` calls
     `RefResolver.resolve(link.anchor, source_type)` and returns
     `[display](/ui/e/<type>/<id>)` (or a `broken` marker). It already skips code spans and
     blocks exactly like the indexer, so render and index cannot disagree. Then render.
  2. Custom inline rule `md.inline.ruler.before("link", "wikilink", rule)` emitting a
     `wikilink` token + `md.add_render_rule("wikilink", ...)`. Cleaner HTML hooks, but
     re-derives code exclusion that any-markdown already owns.
  - Front matter: `front_matter_plugin` produces a `front_matter` token — render it as a
    properties panel from the already-parsed entity, not from the token.
  - Disable raw HTML (`MarkdownIt("commonmark", {"html": False})`) or sanitize; vault notes
    can contain anything.
- **Mermaid / math (client-side, lazy):** mermaid 12.1.0 (2026-10-02) is **1.57 MB gz** —
  load only on pages that contain a `mermaid` fence. KaTeX 0.19.0 (2026-10-01): 75.9 kB gz
  JS + 3.5 kB CSS + fonts. Alternative for math: server-side marks via `dollarmath`, client
  KaTeX auto-render.
- **MCP Apps fit:** server-side rendering means the sandbox receives finished HTML.
  KaTeX needs its fonts inlined (data URIs) or `font-src`; mermaid works vendored (no
  `eval` found in a scan of the dist file; it does spawn a worker in one path) but its size
  makes it a poor default inside a tool result.
- Sources: [markdown-it-py](https://github.com/executablebooks/markdown-it-py) /
  [docs: plugins & rules](https://markdown-it-py.readthedocs.io/en/latest/using.html) ·
  [mdit-py-plugins docs](https://mdit-py-plugins.readthedocs.io/) / [PyPI](https://pypi.org/project/mdit-py-plugins/) ·
  [mistune PyPI](https://pypi.org/project/mistune/) · [mermaid npm](https://www.npmjs.com/package/mermaid) ·
  [KaTeX npm](https://www.npmjs.com/package/katex).

## 6. Graph view

| Lib | Version (date) | gz | Loads without bundler | Notes |
|---|---|---|---|---|
| **force-graph** | 1.52.0 (2026-09-28) | 56.3 kB (UMD min); `force-graph.mjs` 51 kB raw but imports bare d3 specifiers | **UMD single file: yes** | canvas, d3-force inside, built for "notes graph" look; zoom/pan/click/hover |
| cytoscape | 3.34.3 (2026-09-07) | 135.7 kB (`cytoscape.esm.min.mjs`, no deps) | yes (single ESM file) | richest API (layouts, selectors, styling); best for the Notion-style relationship explorer with typed edges |
| sigma + graphology | sigma 3.0.3 (2026-04-30; 4.0 in beta) + graphology 0.26.0 (2025-01-26) | 47.2 + 13.9 kB | UMD yes; ESM build imports `graphology` bare → importmap | WebGL, scales to 10k+ nodes; needs a layout lib (graphology-layout-forceatlas2) on top |

- **Recommendation:** force-graph for the global/local graph (one vendored file, right
  look). Revisit cytoscape if the relationship drill-down wants typed-edge styling and
  layouts beyond force. Sigma only if the vault outgrows canvas (thousands of nodes).
- Data: `/ui/graph.json` from `GraphRouter.edges` / `walk`; local graph = `walk` depth 1–2.
- **MCP Apps fit:** all three vendor as one file; the only `Function(` hit in force-graph
  and cytoscape is lodash's `Function("return this")` global-object fallback, reached only
  when `globalThis`/`self` lookup fails; sigma has none. Data from a tool result is the
  natural input (they take a JSON node/edge list).
- Sources: [force-graph](https://github.com/vasturiano/force-graph) / [npm](https://www.npmjs.com/package/force-graph) ·
  [cytoscape releases](https://github.com/cytoscape/cytoscape.js/releases) ·
  [sigma releases](https://github.com/jacomyal/sigma.js/releases) · [graphology npm](https://www.npmjs.com/package/graphology) ·
  file lists via [jsDelivr data API](https://data.jsdelivr.com/v1/packages/npm/force-graph@1.52.0?structure=flat).

## 7. Editing (later)

### Markdown-source editor: CodeMirror 6

- Current: `codemirror` 6.0.2 (basicSetup meta-package, 2025-06-19), `@codemirror/view`
  6.43.13 (2026-09-22), `@codemirror/lang-markdown` 6.5.2 (2026-08-04).
- **No-bundler trap:** CodeMirror's own docs say browsers' module resolution is "too
  primitive" for NPM module collections and recommend a bundler. Measured: two separate
  esm.sh `?bundle` files (`codemirror` 121 kB gz, `lang-markdown` 162 kB gz) **each embed
  their own `@codemirror/state`** — two instances of state is the known breakage
  (extensions from one are not recognised by the other).
- Node-free paths:
  1. **importmap** pinning every `@codemirror/*` and `@lezer/*` package to exact-version,
     *unbundled* esm.sh URLs, vendored (~15 files; same URL = one instance).
  2. **One-time dev bundle**: `npx esbuild entry.js --bundle --format=esm --minify` run by a
     developer, output committed (~200–250 kB gz expected for basicSetup + markdown, not
     measured). esbuild 0.28.2 (2026-08-08). Python-side options don't fit: PyPI `esbuild`
     0.1.2 is from 2021; `esbuild-py` 0.1.6 binds the Transform API only — not a bundler.
- **ink-mde** 0.34.0 (2024-09-28): CodeMirror-based Markdown editor; no release in two years
  → dormant. Reject.
- **Plain `<textarea>` + server preview:** zero JS, works today, honest v1 for editing.
- **Optimistic concurrency pairing:** `entity.read` returns `version` (SHA-256 of the
  canonical file); `update`/`delete`/`move` accept it and answer `version_conflict` with
  `details={expected, actual}` (`openspec/specs/optimistic-concurrency/spec.md`). The
  editor form carries `version` as a hidden field; on 409-equivalent the server re-renders
  the editor with a diff/merge choice. The SSE "changed" event for the open URI lets the
  page warn *before* save ("changed on disk — reload / keep mine").

### Rich (Notion/Confluence-style) editor — what the user's model implies

- A Notion/Confluence model means: entity pages with a **relationship sidebar** (backlinks,
  `contains`/`contained_in`, typed edges), drill-down navigation, and eventually
  **block-level WYSIWYG** rather than a source editor.
- The drill-down sidebar is pure server rendering + htmx (`GraphRouter.backlinks`,
  `contains`, `contained_in`, `walk`) — no editor implication, and it is the strongest
  reason to keep views as server fragments.
- Rich editing points to the **ProseMirror family**, not CodeMirror:
  - **Milkdown** (`@milkdown/kit` 7.22.2, 2026-09-23; `@milkdown/crepe` ready-made editor)
    is Markdown-native (remark round-trip) — best fit for a Markdown vault. Crepe pulls
    vue, katex, codemirror, lodash-es → needs a bundle step.
  - **Tiptap** 3.31.4 (2026-09-30) + `@tiptap/markdown` (uses `marked`) — larger ecosystem,
    Markdown is an add-on serialization.
  - **BlockNote** 0.55.0 — React + yjs; violates the no-React constraint. Reject.
- Implications: (1) a bundle step becomes unavoidable for editing; keep it a committed
  artefact built by `npx esbuild`, outside `make check`. (2) Round-trip risk: frontmatter,
  `[[wikilinks]]`, managed regions must survive WYSIWYG → Markdown; edit the body only,
  keep frontmatter in a form, and add wikilink as a custom node. (3) Start with CodeMirror
  (source) because it is lossless; add Milkdown later behind the same `version` contract.
- **MCP Apps fit:** CodeMirror and ProseMirror use no `eval` but inject styles at runtime
  (CodeMirror via `adoptedStyleSheets`/`<style>` through style-mod) → needs
  `style-src 'unsafe-inline'` or a nonce; editors are better as the **browser** UI than as
  an MCP App.
- Sources: [CodeMirror bundling example](https://codemirror.net/examples/bundle/) ·
  [@codemirror/view npm](https://www.npmjs.com/package/@codemirror/view) ·
  [esm.sh](https://esm.sh/) · [esbuild npm](https://www.npmjs.com/package/esbuild) ·
  [esbuild-py](https://github.com/keller-mark/esbuild-py) ·
  [ink-mde releases](https://github.com/davidmyersdev/ink-mde/releases) ·
  [Milkdown](https://milkdown.dev/) / [npm](https://www.npmjs.com/package/@milkdown/kit) ·
  [Tiptap](https://tiptap.dev/) / [@tiptap/markdown npm](https://www.npmjs.com/package/@tiptap/markdown) ·
  [@blocknote/core npm](https://www.npmjs.com/package/@blocknote/core).

## 8. Command palette, keyboard nav, transitions

- **ninja-keys** 1.2.2: last release 2022-07-01, repo last push 2024-07; depends on `lit`
  and `hotkeys-js` (bare imports) → needs esm.sh bundle, 16.9 kB gz. Reject.
- **Own ~100 lines:** native `<dialog>` + `<input>` with `hx-get="/ui/palette?q=…"
  hx-trigger="input changed delay:100ms"` returning `<li role="option">` rows from
  `SearchRouter.search` (hybrid search already exists); arrow keys/Enter/Esc and `Cmd-K`
  in a small ES module; `aria-activedescendant` for a11y. Server-side ranking is better
  than any client fuzzy matcher here, because search is already hybrid.
- **View Transitions:** same-document — Chrome 111, Safari 18.0, Firefox 144 (all
  shipping). Cross-document (`@view-transition { navigation: auto; }`) — Chrome 126,
  Safari 18.2, **not Firefox**. Progressive enhancement only; htmx can wrap swaps in
  `startViewTransition`.
- **MCP Apps fit:** own JS + `<dialog>` works; in the sandbox the palette queries go
  through the host's tool-call bridge instead of `hx-get`.
- Sources: [ninja-keys](https://github.com/ssleptsov/ninja-keys) ·
  [MDN `<dialog>`](https://developer.mozilla.org/en-US/docs/Web/HTML/Element/dialog) ·
  [MDN View Transition API](https://developer.mozilla.org/en-US/docs/Web/API/View_Transition_API) ·
  caniuse data: [view-transitions](https://github.com/Fyrd/caniuse/blob/main/features-json/view-transitions.json),
  [cross-document-view-transitions](https://github.com/Fyrd/caniuse/blob/main/features-json/cross-document-view-transitions.json).

## 9. Precedents

- **SilverBullet** 2.11.1 (2026-09-22): server in Rust (repo languages: TypeScript 4.9 MB,
  Rust 2.3 MB), client TypeScript + **CodeMirror 6** live-preview editor + Preact, built
  with esbuild. Lesson: a serious Markdown editor ends up bundled; they keep client and
  server as separately rebuilt halves.
- **Quartz** 4.5.2 (`package.json`; GitHub releases stop at v4.0.8 2023): static site from
  an Obsidian vault; graph view on **d3 + pixi.js**; local graph depth 1 by default.
  Lesson: local graph (neighbours of the open note) is the useful one; global graph is a
  toy past a few hundred notes.
- **flatnotes** v5.5.5 (2026-08-29): Python **FastAPI** + Whoosh backend, **Vue 3 + Vite**
  frontend, TOAST UI editor, Tailwind 3. Lesson: Python backend did not prevent a Node
  build the moment a WYSIWYG editor was added.
- **Memos** v0.31.0 (2026-09-19): Go backend, React 19 + Vite + Tailwind 4, CodeMirror 6
  packages, mermaid. Full SPA — what this project is avoiding.
- **Pluie** (Go): "Built with Go, Fuego, Gomponents, and HTMX" — Obsidian vault as a site
  with wikilinks, backreferences, file-watcher reload, CSS/JS embedded in the binary.
  Closest precedent to this plan (gomponents ≈ htpy). No tagged releases.
- Sources: [SilverBullet](https://github.com/silverbulletmd/silverbullet) /
  [languages](https://api.github.com/repos/silverbulletmd/silverbullet/languages) ·
  [Quartz graph view](https://quartz.jzhao.xyz/features/graph-view) /
  [package.json](https://github.com/jackyzha0/quartz/blob/v4/package.json) ·
  [flatnotes](https://github.com/dullage/flatnotes) ·
  [Memos web/package.json](https://github.com/usememos/memos/blob/main/web/package.json) ·
  [Pluie](https://github.com/EwenQuim/pluie).

---

## Recommended stack (one screen)

```
uvicorn ─ Starlette(parent, lifespan = mcp_app.lifespan)
          ├─ Mount "/ui"   UiGate(cookie+Origin) → Starlette routes
          │      (pages, /ui/events, /ui/static — below)
          └─ Mount "/"     ServerTokenMiddleware(FastMCP.http_app)  → /mcp/ (unchanged)
   /ui routes:
                 ├─ pages/fragments  → routers in-process → htpy|Jinja2 → HTML
                 ├─ /ui/events       → StreamingResponse ← ChangeEventBus
                 └─ /ui/static       → vendored JS/CSS (StaticFiles)
```

| Piece | Choice | Version | Size (gz) | Why |
|---|---|---|---|---|
| Python: views | htpy (or Jinja2) | 26.5.1 / 3.1.6 | — | typed views; one small dep |
| Python: Markdown | markdown-it-py (present) + mdit-py-plugins | 4.2.0 + 0.6.1 | — | same parser as the indexer; front matter, footnotes, tasklists, math |
| Python: wikilinks | any-markdown `replace_wikilinks` + `RefResolver` (present) | 0.1.0 | — | render ≡ index |
| Python: SSE | Starlette `StreamingResponse` (present) | 1.3.1 | — | no sse-starlette |
| Dev-only | pytailwindcss, `TAILWINDCSS_VERSION=v4.3.3` | 0.3.1 | — | no Node; pinned |
| JS: hypermedia | htmx 4 + `hx-sse` | 4.0.0 | 13.1 + 2.5 | morph built in |
| JS: graph | force-graph (UMD) | 1.52.0 | 56.3 | one file, notes-graph look |
| JS: palette/keys | own ES module + `<dialog>` | — | ~2 | server-side search ranking |
| CSS | Tailwind output (committed) | v4.3.3 | ~4.6 (measured) | `prose` + dark mode |
| Lazy, per page | KaTeX / mermaid | 0.19.0 / 12.1.0 | 79.4 / 1 566 | only when the note needs it |
| Later: editor | CodeMirror 6 via one committed esbuild bundle | 6.x | ~200–250 (est.) | lossless Markdown editing |

**BOM added to `pyproject.toml`:** `htpy` (or `jinja2` declared directly) and
`mdit-py-plugins` in runtime deps; `pytailwindcss` in the dev group. Nothing else — starlette,
markdown-it-py, markupsafe, python-multipart are already locked.
**Vendored files, always loaded:** `htmx.min.js` 13.1 kB + `hx-sse.min.js` 2.5 kB +
`app.css` ~5 kB + own `app.js` ~2 kB ≈ **23 kB gz**. Graph page adds 56 kB.

## Three biggest risks

1. **SSE vs. shutdown.** `serve` runs bare `uvicorn.run`; an open `/ui/events` stream
   blocks graceful shutdown (async-scope documents this exact trap), which would stall
   launchd/systemd restarts and the menubar's stop. Mitigation: generator watches a
   shutdown event set in the lifespan teardown, plus `timeout_graceful_shutdown`; test it
   with a held-open stream.
2. **Editing breaks "no build".** CodeMirror without a bundler duplicates
   `@codemirror/state`; a Notion-style editor (Milkdown/Tiptap) is worse. Mitigation:
   accept one committed `npx esbuild` artefact for the editor only, or ship textarea +
   preview until the editor is clearly worth it.
3. **Young or network-bound tooling.** htmx 4.0.0 is five weeks old (npm still says 2 is
   `latest`); pytailwindcss downloads `latest` from GitHub unless pinned. Mitigation: pin
   both, vendor htmx, commit the CSS, and keep behaviour in our own ES modules so a
   fallback to htmx 2 + idiomorph is a contained change.
