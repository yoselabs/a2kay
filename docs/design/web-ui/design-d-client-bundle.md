# Design D — one compiled client bundle, tools as the only wire

Design, 2026-10-04. Inputs: `docs/research/web-ui-stack.md` (htmx stack),
`docs/research/mcp-apps-as-web-ui.md` (MCP Apps), `guardrails.md`. New input from the user: a
compiled JS app, built once and served as static files by the same Python process, is acceptable.
This doc designs that path and compares it with the server-rendered htmx path.

Measurements on this date: versions and dates from the npm registry; sizes from
`esbuild 0.28.2 --bundle --minify --format=esm` over a minimal entry for each library, then
`gzip -9`. Raw size matters too: inside an MCP host the whole app is inlined into one `ui://` HTML
string returned by `resources/read`, and nothing else can load (§4).

## Verdict

- **If "same views and behavior in the browser and inside Claude" is a real requirement, build
  this design.** One Preact + TypeScript app, built by esbuild into one self-contained
  `app.html`. It is served at `/ui/` and as `ui://kay/app.html`, and it talks only through
  app-only tool calls. The htmx path gives two interaction runtimes for one goal: htmx in the
  browser, and a hand-written fragment swapper with no precedent in the host.
- **Two pieces still render in Python**, so behaviour stays in one place: wikilink resolution
  (server pre-rewrites the body, §5) and all view-model assembly (`ui_*` verbs, §3).
- **Price:** Node becomes a dev and CI prerequisite. About 100 kB gz of MCP SDK is always loaded,
  against about 23 kB for htmx. The UI is tested in JS, outside pytest.
- **Do not build the hybrid.** Inside a host it collapses into this design with fewer features (§8).
- **If MCP Apps stays a bonus behind the Claude Desktop spike**, the htmx design (A/C +
  guardrails) is cheaper and this doc's verdict flips. The fork is this one question, not taste.

## 1. Shape

```
uvicorn ─ Starlette parent (lifespan = mcp_app.lifespan)
          ├─ /ui/            shell.html  (AppBridge host + MCP Client → same-origin /mcp/)
          │   └─ <iframe sandbox="allow-scripts" src="/ui/app.html">   ← the same bytes as ↓
          └─ /mcp/           FastMCP: frozen 12 (model) + ui_* verbs (_meta.ui.visibility=["app"])
                             resource ui://kay/app.html  (text/html;profile=mcp-app)
Claude/VS Code/ChatGPT host ─ iframe(ui://kay/app.html) ─ postMessage ─ host ─ /mcp/ ui_* verbs
```

- **One artefact.** `src/a2kay/ui/static/app.html` holds inlined JS and CSS, built and committed.
  The resource handler and `/ui/app.html` serve the same file. A test asserts byte equality.
- **The app knows one seam**, `ToolCaller.call(name, args) -> structuredContent`. There is one
  implementation: ext-apps `App.callServerTool`. The browser shell is a real MCP Apps host, so the
  app never learns which surface it is on.
- **Browser path: in-page AppBridge shell (picked) over a full-page browser MCP client.**
  - Shell: `new AppBridge(client, hostInfo, caps)` with a TS SDK `Client` +
    `StreamableHTTPClientTransport` to same-origin `/mcp/`. The bridge forwards `tools/call`. The
    shell enforces `isToolVisibilityAppOnly` and sets `hostContext` (theme, style variables,
    `displayMode: "fullscreen"`).
  - Why: the app runs inside an iframe under the spec's default CSP (the server sends it as a
    header on `/ui/app.html`), with host-supplied theme
    variables, exactly as in Claude. So the browser *is* the local MCP Apps test host, and a CSP or
    sizing break shows up at `/ui/` first. `fastmcp dev apps` has the same shape (research §4).
  - A second origin is not needed. The app is ours, so `sandbox="allow-scripts"` without
    `allow-same-origin` gives an opaque origin: no cookies and no parent DOM access.
  - Cost: the shell bundle is 160 kB gz measured (AppBridge + Client). It is localhost only and
    never inlined.
  - Fallback: run the app full-page with `Client.callTool` behind the same `ToolCaller`. That is a
    one-file change. Take it only if iframe sizing fights the layout.
  - Token: `/mcp/` is gated by `X-A2kay-Token`. A same-origin `fetch` may set that header (no
    preflight; the Origin guard passes). `a2kay ui` opens `/ui/#t=<token>`. The shell reads the
    fragment, keeps the token in memory, and calls `history.replaceState`. A fragment is never
    sent to the server or written to access logs. A proper bootstrap waits for auth.

## 2. Framework

| | gz / raw (min entry) | ext-apps fit | editors | agent-writability | toolchain | longevity |
|---|---|---|---|---|---|---|
| React 19.3.0 (2026-09-09) | 68.9 / 223 kB | `./react` hooks (useApp, useHostStyles, useAutoResize, useDocumentTheme); React is an optional peer | all; BlockNote is React-only | best | esbuild alone | best |
| **Preact 10.29.8** (2026-08-01) | **5.7 / 13 kB** (measured on 11.0.0) | the hooks via `--alias:react=preact/compat` | CodeMirror and Milkdown are framework-agnostic; Tiptap React via compat | React idiom, ~same | esbuild alone | 10.x since 2019 |
| Svelte 5.57.1 (2026-09-18) | not measured (toolchain from docs) | none | wrappers | runes (2024) are thin in training data | compiler + `esbuild-svelte` plugin | good |
| Solid 1.9.15 (2026-08-17) | 4.4 kB (no JSX; toolchain from docs) | none | thin | low | JSX needs `babel-preset-solid`; esbuild cannot compile it | fair |
| Lit 3.3.3 (2026-05-14) | 6.1 / 16 kB | none | agnostic ones | medium, more boilerplate | esbuild alone | good (web components) |

- **The SDK sets the size floor, not the framework.** ext-apps 2.0.3's prebuilt `app-with-deps` is
  98 kB gz / 418 kB raw (zod v4 + MCP core). Re-bundling `App` against `@modelcontextprotocol/client`
  2.3.0 measured 131 kB gz, so vendor the prebuilt file pinned to 2.0.3.
  - React total ≈ 170 kB gz / ~650 kB raw before our code.
  - Preact total ≈ 105 kB gz / ~430 kB raw. That is 220 kB less raw text on every host `resources/read`.
- **The React-hooks argument is weak.** `useApp` builds an `App` and calls `connect()`.
  `useHostStyles` and `useDocumentTheme` wrap `applyHostStyleVariables` and `applyDocumentTheme`,
  which are framework-agnostic exports (`dist/src/styles.d.ts`). About 30 lines to own.
- **Pick: Preact 10.29.8, TSX with `jsxImportSource: "preact"`, hooks only. No signals or router
  library.** Routing is a 40-line hash router, because the host gives no navigation primitive.
  - Not Preact 11.0.0: it was published 2026-09-30, four days ago. Move once it has a point release.
  - Moving to React is one esbuild alias, if a React-only dependency ever wins.
- **Discriminator kept:** Preact, React and Lit need one `esbuild` call and no plugins. Svelte and
  Solid each add a compiler stage.

## 3. Data: JSON from `ui_*` verbs, types generated from the server

- **Verified: `structuredContent` is JSON matching `outputSchema`.** It was probed in-process on the
  FastMCP path (`search`, `graph_query`): `Page` items arrive as a JSON array. The page-tsv
  encoding applies to CLI and job output only, so TS generated from `outputSchema` is the true
  shape.
- **App-only verbs.** A new surface marker `"ui"` goes in `routers/_base.py` `_SURFACES`.
  Registration attaches `AppConfig(visibility=["app"])` (FastMCP 3.4.4 `fastmcp/apps/config.py`) on
  the agent `/mcp/` server.
  - Diverges from guardrails §2: an MCP host can only call tools on the server it connected to, so
    `ui_*` verbs must be **present** on `/mcp/`, marked app-only, not absent.
  - `test_mcp_surface_invariant.py` keeps its frozen twelve (descriptors with `"mcp"`).
  - New test: every `"ui"` descriptor carries `visibility == ["app"]`.
- **The leak.** A client without the Apps extension (Claude Code CLI, research §1) ignores
  `visibility` and shows `ui_*` tools to the model.
  - Fix: middleware `on_list_tools` drops `ui_*` unless `ctx.client_supports_extension(UI_EXTENSION_ID)`.
  - Blind spot: the stdio `a2kay bridge` proxy hides the real host's capabilities (research §4).
    The bridge must forward them, or filter itself. The htmx-in-host path has the same problem.
- **Principal.** `ui_*` verbs enter the call context as `ui` whichever MCP session carried them.
  The principal is decided by the verb, not the session (call_context today derives `mcp:<client>`).
- **Verbs (view-models, assembled in Python from wire models):**
  - `ui_entity_page(type, id)`: typed fields joined with `ontology.describe`, the resolved body
    (§5), titled backlinks/outgoing/contains/contained_in, and `version`.
  - `ui_tree(parent?)`, `ui_search(q)`, `ui_graph(uri, depth)`, `ui_changes(after)`.
  - Later: `ui_update(type, id, version, fields?, body?)` (wraps `entity.update`; a conflict
    returns `version_conflict{expected, actual}` unchanged) and `ui_resolve_links(texts)`.
- **TS types and drift, two layers.**
  1. *No Node needed (in pytest):* `ui/schema/tools.json` is a committed snapshot of
     `{name, inputSchema, outputSchema}` for every `ui_*` tool, taken from a live in-memory
     `tools/list`. `test_ui_schema_snapshot` fails when a wire model changes and the snapshot was
     not regenerated (`make ui-schema`).
  2. *Node needed:* `json-schema-to-typescript` 16.0.0 (2026-08-28) turns `tools.json` into
     `ui/src/wire.gen.ts`. `make ui-check` regenerates it and fails on a diff. `tsc --noEmit
     --strict` (typescript 7.0.2, 2026-07-08) then fails every consumer of a renamed field.
  - **Stale-bundle stamp:** the build writes `<meta name="kay-build" content="sha256(tools.json)
    sha256(ui/src/**)">` into `app.html`. A pytest test recomputes both hashes. "Edited TSX, forgot
    to rebuild" and "changed a verb, forgot to rebuild" fail `make check` without Node.

## 4. Inside a host: what the sandbox forces

- **No code splitting.** The default CSP is `script-src 'self' 'unsafe-inline'; connect-src 'none'`
  (spec 2026-01-26), and the self origin is the host's sandbox proxy. A lazy chunk has nowhere to
  load from, and `blob:` is not allowed. Each `ui://` resource is one self-contained HTML file.
  - So the editor is a **second** resource, `ui://kay/editor.html`, with its own entry and bundle.
  - It opens through a model-visible entry tool, or fullscreen from the reader via `ui/message`.
- **No server push.** ext-apps 2.0.3 `app.js` handles `ui/notifications/*`, `tools/list_changed`,
  progress and cancel, and no `resources/updated`. Live update in a host is polling.
  - `ui_changes(after_seq)` reads a bounded ring buffer fed by `ChangeEventBus`. It returns
    `{seq, changed:[uri], resync:bool}`.
  - The app polls every 3 s while visible, and refetches the open page when its uri appears.
  - **The browser uses the same poll**, so one mechanism serves both surfaces. That also sidesteps
    the SSE-vs-shutdown trap in guardrails §6.
  - Verify: the TS `StreamableHTTPClientTransport` may open a standalone GET SSE stream to `/mcp/`.
    Check that serve still exits with a shell tab open; if not, use `json_response` or turn that
    stream off.
- **Theming.** CSS is written only against the spec's host variables (`--color-background-*`,
  `--font-sans`, …). The browser shell supplies the same variables through `setHostContext`, so
  both surfaces share one token set. Tailwind is optional: plain CSS on host variables (~300 lines)
  is enough and removes a binary.
- **Size budget per `resources/read`** (raw, inlined): reader ≈ 430 kB SDK+Preact + markdown-it
  130 kB + our code ~60 kB ≈ **620 kB**. Editor with CodeMirror adds 613 kB raw / 210 kB gz.
  Hosts may cache (spec); no host-side size limit was found documented. **Unknown — test in the
  spike.**

## 5. Markdown and wikilinks

- **The server resolves, the client renders.** `ui_entity_page` returns `body_md`. The server has
  rewritten it with `any_markdown.Markdown.replace_wikilinks` + `RefResolver.resolve`, the same
  code-span exclusion as the indexer: `[[x]]` becomes `[x](kay://entity/<type>/<id>)`, or
  `[x](kay:broken)`. Render and index cannot disagree about links.
- **Client renderer:** markdown-it 15.0.2 (2026-09-11), `html: false`, plus DOMPurify 3.4.16
  (2026-09-23). Measured together: 52 kB gz / 130 kB raw. markdown-it-py 4.2.0 is a port of the
  same parser. Link targets cannot disagree (rewritten server-side). Code-span boundaries are
  decided twice, so an edge case could print a rewritten link as literal text: a vitest fixture
  test covers it.
  - A link renderer rule maps `kay://` hrefs to in-app routes and `kay:broken` to
    `<a data-broken>`.
- **Why not "server returns body HTML"** (saves 52 kB)? The editor decides it. A preview pane and a
  live-preview editor work on Markdown in the client. Server HTML for reading plus client rendering
  for preview is two renderers that drift. With this design, read and preview share one renderer.
  New `[[links]]` typed in the editor resolve through a debounced `ui_resolve_links`.

## 6. Editing future

- Fields: forms generated from `ontology.describe` field types, and `version` held in state.
- On `version_conflict`: show theirs/mine, re-read, reapply.
- A `ui_changes` hit on the open uri warns before save.
- **Body v1: CodeMirror 6** (`@codemirror/view` 6.43.13, 2026-09-22; basicSetup + lang-markdown =
  210 kB gz measured). Lossless.
- **Body v2 (rich), if wanted:** Milkdown `@milkdown/kit` 7.22.2 (2026-09-23, remark round-trip;
  commonmark preset 114 kB gz measured). Wikilinks as a custom node; frontmatter stays in the form.
  - Tiptap 3.31.4 + `@tiptap/markdown`: 142 kB gz measured; Markdown is an add-on serializer.
  - **Reject BlockNote 0.55.0:** its Markdown export is `blocksToMarkdownLossy` (`types` in the
    0.55.0 tarball), and yjs is a hard peer.
- This is where the client bundle pays back: the editor is already in a TS toolchain, typed against
  the same `wire.gen.ts`. The htmx path needs the same esbuild bundle (research §7) and more glue.

## 7. Gate and toolchain

- **Dev/CI only.** `ui/package.json` + lockfile: esbuild, typescript, json-schema-to-typescript,
  vitest 5.0.3 (2026-09-30) + happy-dom 20.14.5, preact, ext-apps, markdown-it, dompurify.
  - Node at runtime: none. Wheel users need no Node: `app.html` is committed.
- **`make check` adds `ui-check`.** It runs `npm ci` (cached), the type regeneration diff,
  `tsc --strict`, vitest, and an esbuild rebuild with a byte-diff against the committed `app.html`.
  - esbuild output is deterministic for a pinned version and the same inputs.
  - **Consequence: Node 24 becomes a prerequisite of Done** (AGENTS §1 allows no carve-outs). This
    is the main cost; the primary dev machine already runs Node 24.
  - The pytest layer (§3 stamp and snapshot) still catches staleness on a machine without Node.
- **Vitest scope:** views render against a fake `ToolCaller` fed with fixtures. The fixtures are
  produced by pytest from a throwaway vault (`tests/ui/fixtures/*.json`, regenerated and diffed),
  so the JS tests eat real verb output.
- **Code rules for TS** (nothing enforces them today): `tsc --strict`, no `any` (a lint rule in
  `tsconfig` / `@typescript-eslint` is optional), `innerHTML` only in the markdown component, and
  `ToolCaller` the only import of ext-apps. A small grep test in pytest is enough for the last two.
- **Python side keeps** guardrails §1/§2/§4 for `ui_*` verbs: import contracts, principal, totality
  over the ontology, run against `ui_entity_page` instead of HTML.

## 8. Head-to-head

| | D: client bundle (this) | htmx SSR (A/C + guardrails) | Hybrid: SSR pages + compiled island |
|---|---|---|---|
| Code (estimate, v1 read-only) | Python ~500 (ui_* verbs, view-models, resource) + TS ~1.8k | Python ~1.5k (htpy views, routes, SSE) + JS ~200 | Python ~1.5k + TS ~1k (editor/graph only) |
| Toolchain added | Node + esbuild + tsc + vitest (dev/CI); none at runtime | pytailwindcss binary; no Node until the editor | both |
| Always-loaded JS | ~105 kB gz (SDK floor) | ~23 kB gz | ~23 kB, plus the island |
| MCP Apps fit | native: the host gets the same `app.html` the browser runs | "tool returns HTML fragment" with no precedent; needs a mini-htmx shell bundle in the host | reading uses the fragment path; the island must ride in the `ui://` template (`innerHTML` does not run scripts) → a separate shell anyway |
| Editing future | CodeMirror/Milkdown inside the same typed app | needs an esbuild bundle + form/editor glue | the island is the editor: good in the browser |
| Testability under `make check` | pytest: schema snapshot, stamp, verb view-models. JS behaviour only with Node in the gate | everything in pytest (crawl, invariants, CSP) | pytest for pages; JS for the island; two harnesses |
| Agent-writability | TSX/hooks: highest training density, but two languages and two gates | htpy is typed and checked by pyrefly, in one language; htmx attributes are thinner in training data | two idioms plus the seam between them |
| Same behaviour across surfaces | **identical code**; the shell is a host | same HTML, different runtime: htmx in the browser, hand-written swapper in the host | browser: htmx + island; host: something else |
| Main failure modes | stale bundle (stamp test); ui_* leak to non-Apps clients; inline size in `resources/read`; ext-apps churn (1→2 in 7 months; pinned); JS bugs invisible to pytest | host path never really built; HTML in tool contracts; SSE-vs-shutdown (§6 guardrails); editor forces a bundle later anyway | everything from both columns; two definitions of "the entity page" |

- **Hybrid's specific defect.** It is the best browser-only design: reading stays in pytest, and
  only the editor and graph take a build. Inside a host, the island cannot ride in a
  server-rendered fragment, so the `ui://` template must carry a bundled shell that fetches
  fragments by tool and mounts islands. That is design D with HTML instead of JSON, plus htmx in
  the browser. Two runtimes, one build: the worst of both for the two-surface goal.

## 9. Open questions and first spikes

1. Claude Desktop + `a2kay bridge` renders `ui://kay/app.html` at ~620 kB raw (research spike 1,
   plus a size probe). If it fails, this design's reason to exist weakens; see the Verdict.
2. The shell holds a `/mcp/` session through `serve` shutdown: no hang (§4 verify).
3. `on_list_tools` filtering via `client_supports_extension`, through the bridge proxy.
4. Does `ui_changes` polling through a host's tool-call path stay under host rate limits? No
   documentation was found.
5. Does `App.connect()` auto-detect a bare parent `AppBridge` without the spec's sandbox-proxy
   handshake (`ui/notifications/sandbox-proxy-ready` exists in `app.js`)?
6. Do hosts surface or require approval for app-initiated `tools/call`? That decides whether
   polling is usable in-host at all.
7. Is a `ui` principal on a host-carried session acceptable for audit, or should it be `ui:<client>`?

Sources: [ext-apps 2.0.3 npm](https://www.npmjs.com/package/@modelcontextprotocol/ext-apps)
(exports `./react`, `./app-with-deps`, `./app-bridge`; `App.connect(transport?)`) ·
[spec 2026-01-26](https://github.com/modelcontextprotocol/ext-apps/blob/main/specification/2026-01-26/apps.mdx) ·
[preact](https://www.npmjs.com/package/preact) · [react](https://www.npmjs.com/package/react) ·
[svelte](https://www.npmjs.com/package/svelte) · [solid-js](https://www.npmjs.com/package/solid-js) /
[Solid JSX compile](https://docs.solidjs.com/) · [lit](https://www.npmjs.com/package/lit) ·
[esbuild](https://esbuild.github.io/) · [markdown-it](https://www.npmjs.com/package/markdown-it) ·
[DOMPurify](https://www.npmjs.com/package/dompurify) ·
[json-schema-to-typescript](https://www.npmjs.com/package/json-schema-to-typescript) ·
[CodeMirror](https://codemirror.net/) · [Milkdown](https://milkdown.dev/) ·
[Tiptap](https://tiptap.dev/) · [@blocknote/core 0.55.0](https://www.npmjs.com/package/@blocknote/core) ·
FastMCP 3.4.4 `fastmcp/apps/config.py` (installed). In-repo probe: `fastmcp_server_from_components`
+ `fastmcp.Client`, `search`/`graph_query` over a throwaway vault, 2026-10-04.
