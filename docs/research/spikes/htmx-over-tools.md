> Findings of a spike branch deleted on 2026-10-10; its code is not kept. Paths below refer to that branch.

# Spike: htmx inside an MCP App, requests rerouted to tool calls

Date 2026-10-04. Branched from spike/mcp-apps (8fa7588); reuses its server, host shell and ext-apps SDK inline trick. htmx.org 4.0.0 (npm dist-tag `next`, published 2026-08-28) and 2.0.11 (dist-tag `latest`). Headless Chrome via Playwright, sandbox `allow-scripts`, default MCP Apps CSP (`script-src 'unsafe-inline'`, no `unsafe-eval`, `connect-src 'none'`).

## Verdict
- htmx 4: yes. An extension replaces the transport through `ctx.fetch`; the rest of the htmx pipeline runs unchanged. hx-get, hx-post, hx-target, swap and fragment scripts tested headless.
- htmx 2: partly. It has no transport hook (XHR is hard-wired). An extension can cancel at `htmx:configRequest`, call the tool and swap with `htmx.swap()`, but indicators, hx-sync queueing and `htmx:afterRequest` are lost. Tested headless.
- Eval: neither version calls eval on the request/swap path; zero htmx CSP violations under the default CSP.
- Not verified: Claude Desktop (same open item as spike/mcp-apps).

## Mechanism (htmx 4)
`#issueRequest` in src/htmx.js at tag v4.0.0 (commit 4195bc0), lines 576-581:
```js
ctx.fetch ||= window.fetch.bind(window)
...
if (!this.#trigger(elt, "htmx:before:request", {ctx})) return;
let response = await ctx.fetch(ctx.request.action, ctx.request);
```
An extension's `htmx_before_request(elt, detail)` sets `detail.ctx.fetch` to a function that calls `callServerTool` and returns `new Response(html, {status})`. After that, htmx still parses HX-* headers, handles status codes, swaps, handles OOB, settles and releases the hx-sync queue in `finally`.

Sources:
- https://raw.githubusercontent.com/bigskysoftware/htmx/v4.0.0/src/htmx.js (L576-581; `registerExtension` L210; `#triggerExtensions` maps `htmx:before:request` -> `htmx_before_request`, L1508).
- src/skills/htmx-extension-authoring.md (also shipped in the npm package as dist/skills/) says: "Overriding fetch: Set `detail.ctx.fetch` to a function returning a Response or Promise<Response>."
- src/ext/hx-preload.js L85 is the in-tree precedent: `ctx.fetch = () => prefetch`.
- https://four.htmx.org/reference/events/htmx-before-request: fires "immediately before the fetch() call".
- Gap: the four.htmx.org extension-authoring guide does not mention `ctx.fetch`. The evidence is the source, the in-repo skill doc and hx-preload.

The extension (hx-mcp-tools.js, 30 lines) treats the URL path as the tool name, takes arguments from the query string (GET) or the URLSearchParams body (POST), checks the tool against an allowlist, maps `isError` to status 500 and a host refusal to 502.

## Mechanism (htmx 2 fallback)
- `defineExtension` -> `onEvent("htmx:configRequest")` returns false, which cancels the XHR (htmx.js 2.0.11 L4541).
- Then `callServerTool`, then `htmx.swap(target, html, api.getSwapSpecification(elt))` (public `htmx.swap` L316; `getSwapSpecification` comes from the internalAPI that `init` receives).
- It must cancel there: the next step, `verifyPath` (L4166/L4583), builds `new URL(path, window.origin)` when `location.protocol` is `about:`. In an opaque srcdoc iframe `window.origin` is the string `"null"`, so a relative path would fail.
- Code: hx-mcp-tools-v2.js, 24 lines.

## CSP / eval
- htmx 4 calls `new Function` only through `#executeJavaScript` (L896-910). Callers: `js:` actions, `hx-confirm js:`, trigger filters `[...]`, `hx-on`, `hx-vals js:`. https://four.htmx.org/docs ("htmx & Eval") says all of these are optional, and that without them `unsafe-eval` can be omitted.
- htmx 4 adds its indicator CSS through `adoptedStyleSheets`, not an inline `<style>`.
- htmx 2: eval appears only behind `config.allowEval` (trigger filters, hx-on, `js:` vars).
- Measured: 2 `script-src eval` violations per page. One is our own `new Function` probe. The other is at `line 44:14461`, which is `try{return new Function("")}catch` inside the ext-apps SDK bundle (zod's eval probe), not htmx. Both are caught; the SDK ran fine.
- Rule for fragments: no `hx-on`, no `js:`, no `[filter]` triggers. Use event names, hx-vals JSON and server-side state instead.
- `<script>` inside swapped fragments runs in both versions (`__fragScripts` counted 4 swaps). htmx re-creates the script elements, and `'unsafe-inline'` allows them. Variant A of spike/mcp-apps could not do this with plain innerHTML.

## Sandbox gotchas (found headless)
1. Forms don't submit. With `sandbox="allow-scripts"` and no `allow-forms`, Chrome blocks submission before the `submit` event fires ("Blocked form submission ... 'allow-forms' permission is not set"). htmx never sees it. Workaround: put `hx-post` on a `type="button"`. Non-GET requests include the enclosing form, so the inputs are still sent. Enter-to-submit is lost unless you add a `keyup[key=='Enter']` trigger, and that trigger needs eval. Whether Claude's iframe grants `allow-forms` is unknown.
2. History. `initialize()` calls `history.replaceState` when `config.history` is on. Set `<meta name="htmx-config" content="history:false">` (v4) or `historyEnabled:false` (v2). Not tested with it on: a sandboxed srcdoc doc may throw there, and init runs in `setTimeout`, so the failure would be silent.
3. URLs. In srcdoc, `document.baseURI` is the host page URL and `location.origin` is `"null"`. A v4 GET therefore reaches the extension as an absolute URL on the host's origin. Take only the pathname.
4. First render. Call `htmx.ajax("GET", "/ui_render?id=...", {target:"#root"})` from the `toolinput` handler after `app.connect()`. Do not use `hx-trigger="load"` with `hx-vals js:` (eval).
5. `hx-confirm` calls `window.confirm`, which is blocked without `allow-modals`.

## Headless result (check_browser.py)

| | htmx 4.0.0 | htmx 2.0.11 |
|---|---|---|
| first render (htmx.ajax -> ui_render) | 436 ms | 309 ms |
| hx-get link -> ui_render, swap | ok | ok |
| hx-post button -> entity_update {id, note}, swap | ok | ok |
| iframe origin / fetch | null / connect-src 'none' | same |
| eval allowed | no | no |
| htmx CSP violations | 0 | 0 |
| scripts in fragments run | yes | yes |
| console errors | one 404 at host-page level (not the app) | none |

## Sizes
htmx 4.0.0 min 36.7 KB. htmx 2.0.11 min 52.2 KB. The page is ~440 KB raw, most of it the ext-apps SDK (402 KB, see spike/mcp-apps).

## Files
- server.py: imports spike/mcp_apps/server.py and adds `show_entity_htmx`, `show_entity_htmx2` (model+app, linked to `ui://spike/entity-htmx{,2}.html`) plus the app-only `ui_render` and `entity_update`. Runs on HTTP :8766.
- hx-mcp-tools.js (v4) and hx-mcp-tools-v2.js (v2): the extensions.
- vendor/htmx-4.0.0.min.js and vendor/htmx-2.0.11.min.js: copied from the npm tarballs.
- check_browser.py: `uv run spike/htmx_tools/server.py &`, then `cd spike/htmx_tools && uv run check_browser.py`.

## Implications for a2kay
- HTML-over-tools (variant A) no longer needs the hand-rolled mini-htmx. htmx 4 plus a 30-line extension supplies targets, swap modes, OOB, sync and indicators. Python stays the only view layer.
- Per view, the tool contract is one app-only render tool plus app-only mutation tools. Each returns a fragment in `structuredContent.html`.
- Fragments must stay eval-free and form-submit-free (button-triggered posts) until Claude's sandbox attributes are known.
