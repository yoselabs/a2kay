> Findings of a spike branch deleted on 2026-10-10; its code is not kept. Paths below refer to that branch.

# Spike: MCP Apps — HTML over tools, and the same ui:// app in a localhost host shell

Date 2026-10-04. Throwaway, fictional data. FastMCP 3.4.4 (same pin as a2kay), ext-apps 2.0.3, MCP TS client 2.x, Preact 10, esbuild 0.25. Headless Chrome via Playwright (channel="chrome").

## Verdict
- HTML over tools works as an MCP App: app-only `render_entity` returns a fragment, the app swaps it in with innerHTML, a delegated click listener on `a[data-entity]` makes more app-only calls. In-app navigation works. Verified headless in /host, not in Claude.
- The same ui:// app runs in a standalone localhost host: /host served by the same FastMCP process, AppBridge(null) + oncalltool -> browser MCP client on same-origin /mcp/. No CORS, Origin guard passes.
- The client-rendered variant (Preact + JSON, `get_entity`) behaves the same in the same shell.
- The stdio proxy (`a2kay bridge` shape) keeps `_meta.ui` on tools, resources and resource contents; ui:// reads and app-only calls pass through.
- The proxy does NOT forward the host's `extensions["io.modelcontextprotocol/ui"]` upstream: the server sees supports_ui=false.
- Not verified: rendering in Claude Desktop (checklist below).

## Built
- server.py: PEP 723, fastmcp==3.4.4; HTTP 127.0.0.1:8765 (/mcp/, /host, /vendor/host-bundle.js) or `--stdio`.
- host.html: the shell (108 lines).
- proxy.py: create_proxy(StreamableHttpTransport(url)) over stdio, same as src/a2kay/owner/bridge.py minus token/launchd.
- build/: `npm ci && npm run build` writes vendor/.
- Checks: check_protocol.py (direct or `proxy`), check_ext_passthrough.py, check_stdio.py, check_browser.py.

| tool | visibility | linked ui:// or role |
|---|---|---|
| show_entity | model+app | ui://spike/entity.html (variant A) |
| show_entity_b | model+app | ui://spike/entity-preact.html (variant B) |
| render_entity | ["app"] | returns the HTML fragment |
| get_entity | ["app"] | returns JSON |
| client_ui_support | ["model"] | diagnostic: ctx.client_supports_extension |

## Verified
- tools/list shows `_meta.ui` `{resourceUri}` / `{visibility:["app"]}`. App-only tools stay in tools/list; hiding them is the host's job.
- resources/read returns `text/html;profile=mcp-app`, `_meta.ui` copied onto the content; identical direct, via proxy, over --stdio.
- Proxy advertises the UI extension itself; upstream sees supports_ui False. Direct browser host sees True.

| check | A (HTML) | B (Preact) |
|---|---|---|
| first render | 385 ms | 227 ms |
| size-changed | iframe 274px | iframe 274px |
| in-app navigation | ok | ok |
| iframe origin | null | null |
| fetch from app | blocked (connect-src 'none') | blocked |
| app call to model-only tool | blocked | not tested |

## Host shell steps
1. Client + StreamableHTTPClientTransport(same-origin /mcp/), advertising the UI extension.
2. tools/list.
3. Call the entry tool, then resources/read the ui:// URI.
4. iframe sandbox="allow-scripts" (no allow-same-origin); srcdoc = HTML with CSP meta from `_meta.ui.csp` (spec default when absent).
5. AppBridge(null): oncalltool checks visibility includes "app" then forwards; onsizechange sets height; oninitialized sends tool input/result.
6. Gotcha: connect the bridge BEFORE setting srcdoc, or ui/initialize is lost and the app hangs.

Not done: separate-origin outer sandbox proxy; a2kay token (needs cookie bootstrap); teardown; setHostContext theming.

## CSP
- Default CSP; everything inlined, nothing blocked except the deliberate fetch probe.
- Variant A has no build step but one trick: app-with-deps.js ends in one `export{...}`; default CSP forbids data:/blob: script URLs, so server.py rewrites it to `globalThis.McpApps={...}` at read time (~10 lines, asserted). Brittle if the SDK tail changes.
- Loading scripts from the server via `resourceDomains` works in /host but probably not in Claude (its sandbox origin can't be assumed to reach localhost). Inline is the portable choice.

## Sizes (raw / gzip)

| artifact | size |
|---|---|
| ui:// variant A | 402 KB / ~98 KB |
| ui:// variant B | 471 KB / ~104 KB |
| host-bundle.js (AppBridge + client + zod) | 686 KB / 158 KB |
| AppBridge without the client | 586 KB / 129 KB |
| node_modules | 30 MB |

One entity per call: HTML 503 chars vs JSON 368. Import `/app-with-deps`, not `.` (601 KB).

## A vs B

| | A: HTML over tools | B: Preact + JSON |
|---|---|---|
| view logic | Python, ~20 lines, pytest-able | JSX, 61 lines |
| app JS | ~40 inline lines | one bundle |
| build | none | npm run build ~60 ms; install ~3 s |
| tool contract | needs app-only HTML twins of read verbs | reuses JSON verbs |
| interactivity | grows into a mini-htmx; scripts in fragments don't run | native |

A fits read-only document views; B fits stateful views. They can be mixed per view.

## Dev loop
- `uv run spike/mcp_apps/server.py`; host.html and vendor/*.js read per request (reload); Python changes need restart; B needs `npm run build`.
- `fastmcp dev apps` not used: 3.4.4 pins ext-apps 1.0.1, loads the SDK from esm.sh, imports prefab_ui (not installed).

## Implications for a2kay
- `a2kay bridge` needs no change to carry `_meta.ui`, ui:// reads or app-only calls.
- ctx.client_supports_extension is useless on the bridge route: either the bridge copies host extensions upstream, or tools never branch on it.
- App-only tools are listed to hosts that ignore visibility (Claude Code CLI): harmless descriptions, and kept out of the frozen set in tests/mcp/test_mcp_surface_invariant.py.

## Claude Desktop checklist
Route 1, stdio direct:
1. Add to claude_desktop_config.json mcpServers: `"mcp-apps-spike": {"command":"uv","args":["run","--quiet","<abs>/spike/mcp_apps/server.py","--stdio"]}`
2. Cmd-Q, reopen. Settings -> Developer shows it running.
3. "use show_entity for person/ada-quill" -> inline card: Ada Quill, fields table, two links.
4. Click Glass Lighthouse -> card switches, no new chat message.
5. Ask which mcp-apps-spike tools it has -> show_entity, show_entity_b, client_ui_support only.
6. Call client_ui_support -> supports_ui true.
7. Repeat 3–4 with show_entity_b.

Route 2, via proxy:
8. `uv run spike/mcp_apps/server.py` in a terminal.
9. Args -> `["run","--quiet","<abs>/spike/mcp_apps/proxy.py"]`, restart Desktop.
10. Repeat 3–7. Expect supports_ui false at 6; rendering should still work if Desktop decides from `_meta.ui` alone.

If nothing renders: note Desktop version; check `~/Library/Logs/Claude/mcp*.log` — does initialize carry the UI extension, is `resources/read ui://spike/entity.html` requested? No read = Desktop doesn't render apps for stdio servers in this build. Read + blank card = CSP or the ~400 KB resource.
