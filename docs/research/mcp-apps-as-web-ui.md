# Research — MCP Apps as a2kay's one UI (in hosts and in a localhost browser shell)

Researched 2026-10-04. Question: build knowledge-base views **once** as MCP Apps (tool →
`ui://` HTML resource rendered by the host in a sandboxed iframe, talking JSON-RPC over
postMessage), and run the **same** views in a standalone localhost page where a small shell
acts as the MCP Apps host and forwards tool calls to the same a2kay server. Goal: one look and
behavior across Claude / other hosts / browser; tools as the only gateway, no separate REST API.

Every external claim carries a primary source. "User-reported" marks GitHub issues filed by
users (no maintainer confirmation) — evidence of behavior, not of intent.

## Verdict (read this first)

- **Standalone half: feasible now, low risk.** The official host-side `AppBridge` runs in any web
  page, can work **without** an in-browser MCP client (`new AppBridge(null, …)` + an
  `oncalltool` handler), and FastMCP already ships a working standalone host (`fastmcp dev
  apps`) that does exactly this shape. a2kay's FastMCP 3.4.4 has native MCP Apps support
  (`AppConfig`, `ui://` MIME default, extension advertised).
- **"Same view inside Claude" half: not available today for a2kay's deployment shape.**
  a2kay is a localhost Streamable HTTP server. Per user reports, Claude Desktop renders MCP Apps
  for remote connectors but falls back to text for config-file / localhost HTTP servers, and
  Claude Code CLI / VS Code extension do not advertise the UI extension at all
  ([claude-code#88881](https://github.com/anthropics/claude-code/issues/88881), opened
  2026-08-22, open, no maintainer reply;
  [claude-code#95149](https://github.com/anthropics/claude-code/issues/95149), opened
  2026-09-17, open, labelled duplicate). The one documented Claude route that fits a2kay is
  **Claude Desktop over stdio** — Anthropic's own MCP Apps getting-started runs example servers
  via `npx … --stdio` in Claude Desktop and they render
  ([claude.com docs](https://claude.com/docs/connectors/building/mcp-apps)). a2kay already has
  that program: `a2kay bridge` (`src/a2kay/owner/bridge.py`), a FastMCP stdio proxy. Whether
  apps render through it is **unverified** — first spike.
- **Recommendation:** build the views as plain MCP Apps (custom HTML, no framework build),
  host them first in an a2kay-served same-origin shell, and treat in-Claude rendering as a
  bonus gated on a 1-hour spike (Claude Desktop + `a2kay bridge`). Do not design views that
  depend on in-host behavior (multi-view navigation, inline-only sizing) until that spike passes.

## 1. MCP Apps status

- **Spec:** SEP-1865 "MCP Apps", extension id `io.modelcontextprotocol/ui`. Stable spec version
  **2026-01-26**; a `draft` spec continues
  ([ext-apps README](https://github.com/modelcontextprotocol/ext-apps),
  [spec 2026-01-26](https://github.com/modelcontextprotocol/ext-apps/blob/main/specification/2026-01-26/apps.mdx),
  [draft](https://github.com/modelcontextprotocol/ext-apps/blob/main/specification/draft/apps.mdx)).
- **SDK:** `@modelcontextprotocol/ext-apps` — 1.0.0 published 2026-01-26; **2.0.0 on
  2026-09-08** (migrated to MCP TS SDK 2.x split packages; handler context changed, e.g.
  `extra.signal` → `extra.mcpReq.signal`); current **2.0.3, 2026-09-25**
  ([releases](https://github.com/modelcontextprotocol/ext-apps/releases),
  [npm](https://www.npmjs.com/package/@modelcontextprotocol/ext-apps)). README states the wire
  protocol stays compatible between 1.x and 2.x.
- **Hosts (official community-maintained matrix,
  [modelcontextprotocol.io/extensions/client-matrix](https://modelcontextprotocol.io/extensions/client-matrix)):**
  Claude (web), Claude Desktop, VS Code GitHub Copilot, Microsoft 365 Copilot, Goose, Postman,
  MCPJam, ChatGPT, Cursor, Archestra.AI, PostHog Code. **Claude Code is not listed.**
- **ChatGPT:** "implements the open MCP Apps standard"; supports `tools/call`, `ui/message`,
  `ui/update-model-context`, inline / carousel / fullscreen / PiP; adds optional `window.openai`
  extensions ([OpenAI docs](https://developers.openai.com/apps-sdk/mcp-apps-in-chatgpt)).
- **VS Code:** "MCP Apps appear inline when an MCP server supports them"
  ([VS Code docs](https://code.visualstudio.com/docs/copilot/customization/mcp-servers)).
- **Claude Code — conflicting user reports:**
  - [#88370](https://github.com/anthropics/claude-code/issues/88370) (2026-08-20, open): widgets
    had rendered "for weeks" in **Claude Code desktop (macOS)** against a **remote OAuth** server,
    then stopped after a server-side rollout of `server/discover` version negotiation (v2.1.234).
  - [#88881](https://github.com/anthropics/claude-code/issues/88881) /
    [#95149](https://github.com/anthropics/claude-code/issues/95149): CLI and VS Code extension
    show text only; localhost/config-file HTTP servers render nowhere in Claude.
  - Likely reconciliation (inference): Code-desktop may render for remote connectors; CLI / VS
    Code do not; localhost HTTP renders on no Claude surface. Treat as unstable.
- **Stability:** spec is stable-versioned, but host behavior is still moving: SDK major bump
  ~7 months after GA, host-side feature-flag regressions (#88370), and per-host deviations
  (Claude `ui.domain` format; `frameDomains` restricted in Claude —
  [design guidelines](https://claude.com/docs/connectors/building/mcp-apps/design-guidelines)).

## 2. The protocol (spec 2026-01-26 unless marked draft)

Source for this section unless noted:
[spec 2026-01-26](https://github.com/modelcontextprotocol/ext-apps/blob/main/specification/2026-01-26/apps.mdx).

- **UI resource:** URI scheme `ui://…`, MIME `text/html;profile=mcp-app`, served via
  `resources/read` as `text` or base64 `blob`. Content is a static template; data flows
  separately via tool input/result. Hosts MAY prefetch/cache; servers MAY omit UI-only resources
  from `resources/list`.
- **Resource `_meta.ui`:** `csp` {`connectDomains`, `resourceDomains`, `frameDomains`,
  `baseUriDomains`}, `permissions` {`camera`, `microphone`, `geolocation`, `clipboardWrite`},
  `domain` (dedicated sandbox origin), `prefersBorder`.
- **Tool `_meta.ui`:** `resourceUri` (the `ui://` view), `visibility`: array of `"model"` /
  `"app"`, default both.
  - **App-only tool (hidden from the model): `_meta.ui.visibility: ["app"]`.** "Host MUST NOT
    include tools in the agent's tool list when their visibility does not include `"model"`."
    Host rejects app `tools/call` for tools lacking `"app"`.
  - Draft adds: "Cross-server tool calls are always blocked for app-only tools."
- **Capability negotiation:** client sends
  `capabilities.extensions["io.modelcontextprotocol/ui"] = {mimeTypes: ["text/html;profile=mcp-app"]}`.
- **App ↔ host messages:**
  - Init: `ui/initialize` (app declares `appCapabilities`; reply carries `hostContext`,
    `hostCapabilities`, `hostInfo`), then `ui/notifications/initialized`.
  - Tool data in: `ui/notifications/tool-input-partial`, `…/tool-input`, `…/tool-result`,
    `…/tool-cancelled`.
  - App requests: `tools/call`, `resources/read`, `ui/message` (post into chat),
    `ui/open-link`, `ui/request-display-mode`, `ui/update-model-context`.
  - Sizing: `ui/notifications/size-changed` (app → host).
  - Context: `ui/notifications/host-context-changed`; teardown: `ui/resource-teardown`.
  - **Draft only:** `ui/download-file`, app-side `tools/list`,
    `ui/notifications/request-teardown`, `sampling/createMessage`
    ([draft](https://github.com/modelcontextprotocol/ext-apps/blob/main/specification/draft/apps.mdx)).
- **Theming:** `hostContext.theme` (`light`/`dark`), `hostContext.styles.variables`
  (standardized CSS custom properties: `--color-background-*`, `--color-text-*`,
  `--color-border-*`, `--color-ring-*`, `--font-sans`, `--font-mono`, `--font-*-size`,
  `--border-radius-*`, `--border-width-regular`, `--shadow-*`), `styles.css.fonts`. Claude's
  concrete values are tabulated in its
  [design guidelines](https://claude.com/docs/connectors/building/mcp-apps/design-guidelines).
  SDK helpers: `applyDocumentTheme`, `applyHostStyleVariables`, `applyHostFonts`
  (`dist/src/styles.d.ts`, ext-apps 2.0.3).
- **Display modes:** `inline`, `fullscreen`, `pip`; app declares
  `appCapabilities.availableDisplayModes`, host declares `hostContext.availableDisplayModes`.
  Claude: inline card, inline carousel, full screen (composer stays visible); mobile renders in
  WKWebView/WebView, not an iframe; inline height auto-fits and is capped
  ([design guidelines](https://claude.com/docs/connectors/building/mcp-apps/design-guidelines)).
- **CSP / sandbox:**
  - Default CSP when `csp` omitted: `default-src 'none'; script-src 'self' 'unsafe-inline';
    style-src 'self' 'unsafe-inline'; img-src 'self' data:; media-src 'self' data:;
    connect-src 'none'`. So **inline scripts/styles work; nothing external loads; no fetch.**
  - **CDN scripts are allowed if declared** in `resourceDomains` (the official overview: "Apps can
    also load external scripts and resources from origins specified in `_meta.ui.csp`" —
    [overview](https://modelcontextprotocol.io/extensions/apps/overview)). Inlining is not
    required, only the safe default.
  - Web hosts use a double iframe: an outer **sandbox proxy on a different origin** with
    `allow-scripts allow-same-origin`, which builds the inner iframe and enforces CSP.
  - Claude: `ui.domain` = first 32 hex of SHA-256(server URL) + `.claudemcpcontent.com`;
    `frameDomains` restricted pending review
    ([getting started](https://claude.com/docs/connectors/building/mcp-apps),
    [design guidelines](https://claude.com/docs/connectors/building/mcp-apps/design-guidelines)).
- **Navigation between views:** no primitive in either spec version. Available moves: the app
  calls tools and re-renders itself; `ui/open-link` for external URLs; `ui/message` to ask the
  model, which may call another UI tool (new iframe). Claude's guidelines say inline apps should
  avoid "Deep navigation such as drill-ins, breadcrumbs, or multiple views"; fullscreen may use
  tabs/pagination ([design guidelines](https://claude.com/docs/connectors/building/mcp-apps/design-guidelines)).
  Consequence: a multi-view KB browser is a **single app with internal routing**, not a set of
  linked `ui://` resources.

## 3. Official SDK pieces (ext-apps 2.0.3, 2026-09-25)

Measured from the npm tarball (`npm pack @modelcontextprotocol/ext-apps@2.0.3`):

| export | file | raw | gzip | deps |
| --- | --- | --- | --- | --- |
| `.` (`App`) | `dist/src/app.js` | 34 KB | 9.6 KB | bare imports `@modelcontextprotocol/client`, `/core`, `zod/v4` |
| `./app-with-deps` | `dist/src/app-with-deps.js` | 418 KB | 98 KB | self-contained |
| `./app-bridge` | `dist/src/app-bridge.js` | 34 KB | 8.8 KB | bare imports `@modelcontextprotocol/client`, `/core`, `zod/v4` |

- **App side (`App`):** `connect()`, `callServerTool()`, `readServerResource()`,
  `listServerResources()`, `sendMessage()`, `openLink()`, `requestDisplayMode()`,
  `updateModelContext()`, `sendSizeChanged()`, `getHostContext()`; events `toolinput`,
  `toolinputpartial`, `toolresult`, `toolcancelled`, `hostcontextchanged`, `teardown` via
  `addEventListener` (`on*` setters deprecated); `autoResize` defaults `true`
  ([App API](https://apps.extensions.modelcontextprotocol.io/api/classes/app.App.html)).
  `connect()` with no transport auto-detects the host
  ([claude.com docs](https://claude.com/docs/connectors/building/mcp-apps)).
- **Host side (`AppBridge`, `PostMessageTransport`):**
  - Constructor `AppBridge(client: Client | null, hostInfo, hostCapabilities, options?)`
    (`dist/src/app-bridge.d.ts:246`). With a client it auto-forwards `tools/call`,
    `resources/read` etc.; **with `null`** "no automatic forwarding is set up and you must register
    handlers manually using `oncalltool`, `onlistresources`, `onreadresource`".
  - Host events/handlers: `onmessage`, `onopenlink`, `onrequestdisplaymode`, `onsizechange`,
    `onupdatemodelcontext`; methods `sendToolInput`, `sendToolResult`, `setHostContext`,
    `teardownResource`; helpers `getToolUiResourceUri`, `isToolVisibilityAppOnly`,
    `isToolVisibilityModelOnly`, `buildAllowAttribute`
    ([AppBridge API](https://apps.extensions.modelcontextprotocol.io/api/modules/app-bridge.html)).
  - Visibility enforcement is the **host's job** — the shell must check
    `isToolVisibilityAppOnly`/`visibility` before forwarding.
- **Can a plain web page host an MCP App?** Yes — officially endorsed: "Build on AppBridge …
  The basic-host example shows how to integrate it"
  ([overview](https://modelcontextprotocol.io/extensions/apps/overview)). The README also says
  there is "no supported host implementation in this repo" beyond that example.
  - [basic-host](https://github.com/modelcontextprotocol/ext-apps/tree/main/examples/basic-host):
    Vite build; outer sandbox iframe on a separate origin (port 8081); connects to
    `http://localhost:3001/mcp` by default.
  - Alternative host framework: `@mcp-ui/client` (React `AppRenderer`, needs a sandbox proxy URL)
    ([mcp-ui](https://github.com/MCP-UI-Org/mcp-ui)).
- **What the shell needs from an MCP client:** either (a) a browser MCP client (TS SDK `Client` +
  `StreamableHTTPClientTransport`) passed to `AppBridge`, or (b) **no client**: `oncalltool` →
  `fetch` to a same-origin endpoint. (b) avoids shipping the TS SDK and zod to the browser.
- **Build step / CDN:**
  - App side: no build needed — `app-with-deps` is one self-contained ESM file; inline it into
    the `ui://` HTML (98 KB gz) or load from a CDN listed in `resourceDomains`. Claude's quickstart
    adds an MCP App "in plain JavaScript with no build step"
    ([claude.com docs](https://claude.com/docs/connectors/building/mcp-apps)).
  - Host side: `app-bridge` has bare imports, so it needs an import map, a bundler, or esm.sh.
    `https://esm.sh/@modelcontextprotocol/ext-apps@2.0.3/app-bridge` resolves the deps
    (checked 2026-10-04). FastMCP's dev host hit a broken esm.sh zod v4 module and patches it
    with an import map (`fastmcp/cli/apps_dev.py`, FastMCP 3.4.4) — **vendor a pre-bundled
    file** rather than depend on esm.sh at runtime.

## 4. Python side — FastMCP

- **Installed:** `fastmcp` **3.4.4** (PyPI upload 2026-07-09), `mcp` **1.28.1** (2026-06-26)
  per `uv.lock`; `pyproject.toml` pins `fastmcp>=3.4,<4`. Latest: FastMCP **4.0.10**
  (2026-09-25), `mcp` **2.3.0** ([PyPI fastmcp](https://pypi.org/project/fastmcp/),
  [PyPI mcp](https://pypi.org/project/mcp/)).
- **Native support since FastMCP 3.0.0** (2026-02-18)
  ([gofastmcp apps overview](https://gofastmcp.com/apps/overview),
  [custom HTML](https://gofastmcp.com/apps/low-level)). In the installed source:
  - `fastmcp/apps/config.py`: `AppConfig` (`resource_uri`, `visibility`, `csp`,
    `permissions`, `domain`, `prefers_border`) serialized to `meta["ui"]`; `ResourceCSP`,
    `ResourcePermissions`, `UI_EXTENSION_ID = "io.modelcontextprotocol/ui"`.
  - `fastmcp/utilities/mime.py`: `ui://` resources default to `text/html;profile=mcp-app`.
  - `fastmcp/server/low_level.py:230`: the server advertises the UI extension unconditionally
    in its capabilities.
  - `Context.client_supports_extension(UI_EXTENSION_ID)` lets a tool return richer/leaner
    results per client (`fastmcp/server/context.py`).
  - Usage: `@mcp.tool(app=AppConfig(resource_uri="ui://kay/browser.html"))` and
    `@mcp.resource("ui://kay/browser.html")` returning HTML.
- **Prefab** (`app=True`, `PrefabAppConfig`, `FastMCPApp` with `@app.ui()` / `@app.tool()`):
  Python-described component trees rendered by a generic `ui://prefab/renderer.html`. Needs the
  `prefab_ui` package — **not installed** in this repo's `.venv`. Custom-HTML is the path
  available with no new dependency.
- **Visibility quirk:** FastMCP drops `FastMCPApp` backend tools (`meta.fastmcp.app` set +
  `visibility == ["app"]`) from `tools/list` server-side, with an in-source note "FIXME: the
  latter isn't correct behavior according to the mcp-apps spec" (`fastmcp/server/server.py:211`,
  `_is_backend_tool`). Plain `@mcp.tool(app=AppConfig(visibility=["app"]))` stays in
  `tools/list`; the host filters it.
- **a2kay surface freeze:** `tests/mcp/test_mcp_surface_invariant.py` pins 12 model-visible tools by
  enumerating router descriptors (`derive_descriptors`, `expose` contains `"mcp"`), not
  `tools/list`. App-only verbs would need a distinct `expose` marking (or registration outside
  routers) so the frozen set stays 12 while app tools exist.
- **Dev host precedent:** `fastmcp dev apps server.py` starts the server, a Starlette dev server
  with a tool picker, a `/mcp` **reverse proxy "avoiding CORS issues"**, and an AppBridge host page
  ([gofastmcp development](https://gofastmcp.com/apps/development); `fastmcp/cli/apps_dev.py`
  pins ext-apps 1.0.1 + TS SDK 1.25.2 from esm.sh). Works with custom HTML apps.
- **Proxy:** `a2kay bridge` uses `fastmcp.server.create_proxy`; the proxy copies upstream
  `mcp_tool.meta` onto proxied tools (`fastmcp/server/providers/proxy.py:161`), so `_meta.ui`
  should survive the hop — unverified end to end.
- **Bridge blind spot:** through `a2kay bridge` the upstream server sees the *proxy's* client
  capabilities, not Claude's, so `ctx.client_supports_extension(UI_EXTENSION_ID)` cannot detect
  the real host on the stdio route. Any per-client branching must happen in the bridge or not at all.

## 5. "htmx over tool calls" vs client-side rendering

- **Precedent:** none found for "tool returns an HTML fragment, app swaps it in" (searched
  2026-10-04). Nearest relatives:
  - **Prefab** — server describes UI (JSON component tree), a generic renderer draws it
    ([gofastmcp prefab](https://gofastmcp.com/apps/prefab)).
  - **mcp-ui** `rawHtml` / `remoteDom` resource types
    ([mcp-ui](https://github.com/MCP-UI-Org/mcp-ui)).
- **Mechanics, from the spec's default CSP:**
  - A tool can return the fragment in `structuredContent` (any JSON value in ext-apps 2.x
    schemas — [releases](https://github.com/modelcontextprotocol/ext-apps/releases)) or as text;
    the app does `el.innerHTML = result.structuredContent.html`.
  - `'unsafe-inline'` covers inline styles and inline handlers in swapped HTML.
  - `<script>` inserted via `innerHTML` does not execute (DOM behavior), so behavior must live in
    the app shell: event delegation on `data-tool="entity_read" data-args='…'` attributes is a
    ~30-line "mini htmx". Real htmx would have to be inlined or loaded from a declared
    `resourceDomains` CDN.
  - Cost: model-visible tools would return HTML to the model unless split. Use app-only twins
    (`visibility: ["app"]`) for fragment tools, or branch on
    `client_supports_extension` — keeps the agent surface JSON/markdown.
- **Client-side JSON rendering (no build):** Preact + `htm`, Lit, or vanilla web components
  inlined into the `ui://` HTML. The ext-apps repo ships Preact and vanilla starters
  ([examples](https://github.com/modelcontextprotocol/ext-apps/tree/main/examples)).
- **Tradeoff:**
  - Server-rendered HTML: one renderer in Python (Jinja-like), trivial app JS, tests in pytest;
    larger payloads; HTML shape leaks into tool contracts.
  - Client-rendered JSON: reuses existing verb outputs unchanged (the 12 tools already return
    JSON/markdown); more JS to own; theming via host CSS variables either way.

## 6. In-repo facts

- **Auth today:** `src/a2kay/transport/server_token.py` — `ServerTokenMiddleware` gates **every
  HTTP request** on header `X-A2kay-Token` (constant-time compare, 401 JSON on miss). Token is
  a stable per-instance secret in a 0600 file `agent.token` under the derived root.
  `build_agent_http_app` (`src/a2kay/serve.py`) wraps the whole `server.http_app(path="/mcp/")`.
- **Host/Origin guard:** on (FastMCP default for the agent surface, `src/a2kay/transport/endpoint.py`).
  For a loopback host, FastMCP's `HostOriginGuardMiddleware` validates `Origin` and allows
  same-origin; a foreign origin (other port) gets 403 unless `allowed_origins` is set
  (`fastmcp/server/http.py`).
- **CORS:** none configured in `src/a2kay`. FastMCP: "Configure CORS separately when browser
  JavaScript must read cross-origin responses" (`fastmcp/server/http.py`). A custom header
  forces a preflight `OPTIONS`, which the token middleware would 401.
- **What a localhost page needs to call `/mcp/` directly:**
  - Be **same-origin** with `/mcp/` (serve the shell from a2kay itself via a FastMCP custom
    route / `routes=`), which removes CORS and passes the Origin guard. Same shape as
    `fastmcp dev apps`' `/mcp` proxy.
  - Get the token into the page without exposing it. Open design point: today the shell route
    itself would be 401. Options: exempt the shell path and bootstrap via a one-time code opened
    by the CLI/menubar (`a2kay ui` → `http://127.0.0.1:PORT/ui#code`) exchanged for an `HttpOnly;
    SameSite=Strict` cookie the middleware also accepts; or a separate shell route that
    proxies to `/mcp/` server-side and injects the header.
- **MCP resources today:** `src/a2kay/mcp/resources.py` registers `kay://entity` (index),
  `kay://entity/{type_}` (browse), `kay://entity/{type_}/{id_}` (markdown), all read-only and
  audited. **No `ui://` resources** exist. Templated resources needed a `ResourceContent` wrap to
  keep their MIME type (fastmcp 3.4.4 quirk noted in that file) — check the same for any
  templated `ui://` resource (prefer fixed URIs for views).

## 7. Precedents

- **Official examples** (React, Vue, Svelte, Preact, Solid, vanilla starters; map, PDF,
  wiki-explorer, system-monitor, etc.):
  [ext-apps/examples](https://github.com/modelcontextprotocol/ext-apps/tree/main/examples).
- **Same app in a host and standalone:**
  - `basic-host` (official) — any example server's views run in a plain browser page.
  - `fastmcp dev apps` — FastMCP's own browser host for the same `ui://` views a chat client
    renders; closest match to the proposed a2kay shell.
  - MCPJam, Postman — inspector-style hosts that render MCP Apps outside chat
    ([client matrix](https://modelcontextprotocol.io/extensions/client-matrix)).
  - No project found that uses an MCP Apps host shell as its **primary product UI**.

## Recommended shape

1. **Same-origin shell + client-rendered single app (recommended).**
   - One `ui://kay/app.html` (inlined `app-with-deps` + Preact/htm or vanilla, internal
     routing: search → entity → graph). Model-visible entry tools (`search`, `entity_read`)
     link it via `_meta.ui.resourceUri`; a few app-only read verbs as needed.
   - a2kay serves `/ui/` (shell: vendored `app-bridge` bundle + `AppBridge(null)` with
     `oncalltool` → same-origin `/mcp/` or an internal call), with the token handled by a cookie
     bootstrap.
   - + Reuses existing JSON verbs; one view codebase; no REST API; works today in the browser.
   - − Owns some JS; host-side visibility check is the shell's job.
2. **Same shell + server-rendered fragments ("htmx over tools").**
   - App-only `*_view` tools return HTML; the app swaps and delegates clicks to tool calls.
   - + Almost all logic in Python/pytest; tiny app JS.
   - − No precedent; parallel HTML tools beside the 12; fragments are useless to text-only hosts;
     payloads bigger.
3. **Prefab (`FastMCPApp`).**
   - + Zero JS; FastMCP-native; dev host included.
   - − New dependency (`prefab_ui`); renderer is a generic component kit, so a2kay's look is
     Prefab's; renderer CSP/CDN pulled in; tied to FastMCP's evolving app API (3.x → 4.x).

## Top risks

- **Host support gap (largest):** no Claude surface renders apps from a localhost HTTP server
  (user-reported, #88881); Claude Code CLI/VS Code don't advertise the extension (#95149).
  Claude Desktop via stdio (`a2kay bridge`) is the documented route but unverified for a proxy.
- **Protocol churn in the stack:** #88370 — widgets vanished when Claude rolled out
  `server/discover` negotiation and the Python SDK 1.28.x rejected the method. a2kay is on
  `mcp` 1.28.1, held below 2.0 by FastMCP 3.4.4 itself (`fastmcp-slim` 3.4.4 requires
  `mcp<2.0,>=1.24.0`) and the repo pin `fastmcp>=3.4,<4` (latest 4.0.10 / `mcp` 2.3.0). Expect an upgrade
  before in-host rendering is reliable.
- **SDK churn:** ext-apps 1.x → 2.0 (2026-09-08) changed the host handler context; FastMCP's own
  3.4.4's dev host pins 1.0.1. Vendor and pin the bridge bundle.
- **Sandbox/CSP:** default blocks all network and external scripts; anything not inlined must be
  declared in `resourceDomains`. Claude restricts `frameDomains` and needs its hashed
  `ui.domain`. Mobile Claude uses a WebView with no iframe semantics.
- **UX mismatch:** Claude's guidelines discourage multi-view navigation inline; a KB browser fits
  only fullscreen in hosts, while the standalone shell can be full-page. Same code, different
  layout constraints — design container-query layouts from 320 px.
- **Security:** the shell becomes a browser-reachable path to the agent surface; the token
  bootstrap must not put the secret in a URL query or a non-HttpOnly store, and the Origin guard
  must stay on.
- **Dev loop:** `ui://` HTML is fetched via `resources/read`, so edits need a resource reload or
  host re-render; `fastmcp dev apps` (`--reload`) covers the server side, but in-Claude testing
  needs a Desktop restart per config change
  ([claude.com docs](https://claude.com/docs/connectors/building/mcp-apps)).

## First spikes (in order)

1. Claude Desktop + `a2kay bridge`: one tool with `_meta.ui.resourceUri` → does it render?
   Also: does a stdio server need `ui.domain` (Claude documents the SHA-256(server URL) recipe
   only for URL servers) — the likely first failure; and does the proxy forward the host's
   extension capability upstream.
2. Same-origin `/ui/` shell with vendored `app-bridge` and `AppBridge(null)` + `oncalltool`.
3. Decide app-only verb `expose` marking so `test_mcp_surface_invariant.py` keeps its frozen 12.
