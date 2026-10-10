> Findings of a spike branch deleted on 2026-10-10; its code is not kept. Paths below refer to that branch.

# Spike: MCP Apps first-paint idiom, and forms inside the host sandbox

Date 2026-10-05. Branched from spike/htmx-over-tools (6b1cece). Reuses its htmx 4.0.0, the ext-apps SDK inline trick and the /host shell. Fictional data. Headless Chrome via Playwright. Claude Code 2.1.259 for the model-visibility run. Not verified: Claude Desktop (checklist at the end).

## Verdict
- First paint: put the HTML fragment in the tool result's `_meta["a2kay/html"]`. Keep `content` as a one-line summary for the model. Omit `structuredContent`. The app paints from `ui/notifications/tool-result`, which the host sends anyway, so first paint makes zero app-initiated calls (measured). `ui_render`-style app-only tools are only needed for later navigation and posts.
- The model does not see `_meta`. In Claude Code the model gets the `content` text and the HTML never enters context (measured). `structuredContent` is the wrong place: Claude Code gives the model the `structuredContent` JSON instead of `content` (measured, and stated in Anthropic's docs).
- Fallback chain in the app: `_meta` -> `structuredContent.html` -> one `idiom_render` call. That last step covers hosts that strip `_meta` (ChatGPT, Cursor, ext-apps basic-host). It costs one call.
- Forms: no primary source says whether Claude's app iframe has `allow-forms`. Without it, native submit, Enter-to-submit, `requestSubmit()` and `<form hx-post>` all fail silently (measured). Recommended pattern, which works in all four sandboxes tested with exactly one call per Enter: hx-post on a `type=button`, plus a delegated keydown-Enter handler in the shell, plus a `submit` preventDefault safety net.

## Q1. Where per-call HTML goes

### What the sources say

| field | spec 2026-01-26 (apps.mdx L1473-1475, same in draft) | maintainer (ext-apps #380, ochafik, 2026-01-28) | Claude Code (measured) | Claude Desktop / claude.ai |
|---|---|---|---|---|
| `content` | "Text representation for model context and text-only hosts" | model-bound; keep it a short summary | model sees it | model sees it (assumed) |
| `structuredContent` | "Structured data optimized for UI rendering (not added to model context)" | host sends it to the model "only if `content` was empty" | **model sees it, in place of `content`** | Desktop strips it from tool-result before it reaches the view (ext-apps #696, open; Desktop 1.18286.2, 2026-07). claude.ai delivers it (#696 comment) |
| `_meta` | "Additional metadata ... not intended for model context" | "Pass data the model doesn't need to see in `_meta`" | **not sent to the model** (the view's data only) | forwarded to the view, per a community report in #646. Not verified here |

- The spec has no dedicated "use `_meta` for UI-only data" rule. It has the Best Practices bullets above, and the maintainer reading in #380 says to use `_meta`. The visibility clarification has not reached the spec: the SEP-2200 PR was closed unmerged (`mergedAt` null), and the SEP-1624 issue was closed as completed on 2026-03-04 with no visibility rule added to apps.mdx.
- Anthropic, claude.com/docs/connectors/building/mcp-apps/quickstart: when the tool returns `structuredContent`, "the `tool_result` Claude receives is that JSON object as a string ... rather than your `content` text." (Claude Code.)
- Hosts drift. #380 (jwoods02, 2026-04) reports that ChatGPT and Cursor strip `_meta` from tool-result. #646 reports that the ext-apps basic-host drops it too. Our shell forwards it, because the MCP TS client 2.x keeps `_meta` on `callTool` results and the App SDK passes it through to the `toolresult` event.
- Size cap: claude.ai and Desktop write tool results over ~150,000 characters to the code-execution sandbox, and the app gets a file pointer instead of the result (troubleshooting doc). The `_meta` HTML counts toward that cap, so keep first-paint fragments small.
- Sequence: ui:// is a static template that hosts may prefetch or cache. The spec's UI-initialization diagram (L1290-1320) sends `tool-input` and then `tool-result` to the view after `initialized`. That makes the tool result the natural first-paint channel.

### Claude Code run (stdio, `claude -p --strict-mcp-config`, scratch config)
- `show_entity_idiom` -> the model got `[{"type":"text","text":"Showing Ada Quill (person/ada-quill) in an interactive view. ..."}]`. The 600-character HTML in `_meta` appeared only in the client's `tool_use_result` record, never in the model's tool_result.
- `show_entity` (returns `structuredContent` {id, title}) -> the model got `"{\"id\":\"person/ada-quill\",\"title\":\"Ada Quill\"}"`. The `content` text was dropped.
- Claude Code does not advertise the UI extension, so app-only tools (`idiom_render`, `probe_echo`, `ui_render`, ...) are ordinary tools there. They were deferred and reachable through ToolSearch. The spec's rule that hosts must not list them binds only UI-capable hosts.
- Token cost if `entity_read` carried HTML in `structuredContent`: on Claude Code, the whole fragment would reach the model on every read, and the text summary would be lost. In `_meta` the HTML costs nothing in model context. It still counts toward the host's result-size cap and the wire bytes.

### Built
- `show_entity_idiom` (model + app, linked to `ui://spike/entity-idiom.html`) returns `ToolResult(content=summary, meta={"a2kay/html": fragment})`. FastMCP 3.4.4 emits `_meta` once `meta=` is set.
- App: on `toolresult`, read `_meta["a2kay/html"]` (then `structuredContent.html`, then one `idiom_render` call). The HTML goes through htmx via `htmx.ajax("GET", "/_local/first")`. The extension serves `/_local/<key>` from an in-page Map without calling any tool, so htmx processing (hx-* wiring, fragment scripts) runs exactly as it does for navigation.
- Navigation and posts: app-only `idiom_render` and `idiom_update` go through `hx-mcp-tools.js`. This is a copy of the htmx_tools extension with the allowlist moved to `<meta name="mcp-tools">`, the `/_local/` path added, and the response read from `_meta["a2kay/html"]` first.

### Headless (check_browser.py, /host-idiom shell)

| sandbox | host strips | first paint via | app calls before paint (host log) | nav | Enter in note field |
|---|---|---|---|---|---|
| allow-scripts | nothing | `_meta` | 0 | ok | 1 x idiom_update |
| allow-scripts | structuredContent (Desktop #696) | `_meta` | 0 | ok | 1 x idiom_update |
| allow-scripts | `_meta` (ChatGPT/Cursor) | fallback call | 1 (idiom_render) | ok | 1 x idiom_update |
| allow-scripts allow-forms | nothing | `_meta` | 0 | ok | 1 x idiom_update |

First paint took 240-470 ms including the host page load. The earlier spike's `htmx.ajax -> ui_render` path took 436 ms and always cost one call.

## Q2. Sandbox attributes and forms

### What the sources say
- Spec 2026-01-26 L470-487: only the outer sandbox proxy, which web hosts must use, has fixed attributes: "MUST have ... `allow-scripts`, `allow-same-origin`". No attributes are mandated for the inner View iframe. The host may pass an override in `ui/notifications/sandbox-resource-ready` `params.sandbox` (L1253). The `allow` attribute covers only camera, microphone, geolocation and clipboard-write. ext-apps #320 ("Finalize permissions", open) lists `allow-forms` among sandbox tokens the spec does not cover yet.
- ext-apps reference basic-host (commit 82221c0, 2026-09-25): the inner iframe gets `"allow-scripts allow-same-origin allow-forms"` (examples/basic-host/src/sandbox.ts:46). The outer proxy gets the same string (implementation.ts:171). The AppBridge doc example uses `sandbox: "allow-scripts"` (src/app-bridge.ts:730).
- Claude, the only primary statement found: "the iframe sandbox includes `allow-same-origin`", with origin `*.claudemcpcontent.com` (claude.com/docs/connectors/building/mcp-apps/instance-supersession). Anthropic docs say nothing about `allow-forms`. Claude mobile renders apps in WKWebView/WebView, not an iframe (design-guidelines), so forms may behave differently there.
- The local Claude Desktop app.asar contains no `allow-forms` string, but it does list `*.claudemcpcontent.com` / `sandbox.claudemcpcontent.com` origins. The renderer comes from claude.ai remotely, so this proves nothing either way.
- Third-party pages (A2UI guides) cite `allow-scripts allow-forms allow-popups allow-modals` for MCP Apps. That is not a Claude source.

### Probe (show_form_probe -> ui://spike/form-probe.html)
The page shows two tables: a sandbox fingerprint (origin, localStorage, inferred allow-forms, eval) and the results per case. Auto tests run after connect. The page asks for real Enter presses in B, D and F. Buttons: window.open, confirm(), and "Post results to chat" (`ui/message`). Every submit is preventDefault'ed, so a granted allow-forms never navigates the srcdoc away. `form.submit()` is not tested: it fires no event and cannot be prevented.

Headless, with Playwright `press("Enter")` as a trusted keypress:

| case | allow-scripts | + allow-forms | + allow-same-origin | + same-origin + forms |
|---|---|---|---|---|
| A native type=submit click | no (0 submit events) | yes | no | yes |
| B Enter in a lone input | no | yes | no | yes |
| C requestSubmit() | no | yes | no | yes |
| D `<form hx-post>` (click / Enter) | no (0 calls) | yes (2 calls) | no | yes |
| E hx-post on type=button | yes (1) | yes (1) | yes | yes |
| F Enter -> keydown handler -> button.click() | yes, 2 calls = 1 auto + 1 Enter | yes, 2, no double post | yes | yes |
| origin / localStorage | null / blocked | null / blocked | host origin / ok | host origin / ok |

Without allow-forms, Chrome blocks submission before the `submit` event fires, so nothing (htmx included) can hook it. `preventDefault` on keydown cancels implicit submission, which is why F posts exactly once when allow-forms is granted.

### Recommended form pattern (works with or without allow-forms)
```html
<form>
  <input type="hidden" name="id" value="...">
  <input name="note">
  <button type="button" data-enter-default hx-post="/entity_update" hx-target="#root">Add</button>
</form>
```
```js
// once, in the app shell (no hx-on, no eval)
document.addEventListener("keydown", (e) => {
  if (e.key !== "Enter" || e.isComposing || e.shiftKey || !(e.target instanceof HTMLInputElement)) return;
  const btn = e.target.form?.querySelector("[data-enter-default]");
  if (btn) { e.preventDefault(); btn.click(); }
});
document.addEventListener("submit", (e) => e.preventDefault()); // never let srcdoc navigate away
```
- Don't use `type=submit`, `<form hx-post>` or `requestSubmit()`.
- For non-GET requests, htmx includes the enclosing form's fields. Textareas keep Enter as a newline.

## Files
- server.py: imports htmx_tools/server.py. Adds `show_entity_idiom`, app-only `idiom_render` / `idiom_update`, `show_form_probe`, app-only `probe_echo`, and the `/host-idiom` route. HTTP :8767 or `--stdio`.
- hx-mcp-tools.js: the extension (allowlist from meta, `/_local/`, `_meta` first).
- probe_body.html, probe.js: the probe page.
- host.html: the base shell plus `?sandbox=` and `?strip=structuredContent|_meta|both`.
- check_browser.py: `uv run spike/apps_idiom/server.py &`, then `cd spike/apps_idiom && uv run check_browser.py`.

## Implications for a2kay
- Model-visible read tools can serve the UI too: `content` = markdown/summary for the model, `_meta["a2kay/html"]` = fragment for the view. No HTML twins are needed for first paint. App-only render tools remain for navigation.
- Do not use `structuredContent` for anything large on model-visible tools: on Claude Code it replaces `content` in model context.
- App-only tools are ordinary tools on Claude Code, which is not a UI host (see the base spike).
- Fragments: no `type=submit`, no `<form hx-post>`. Use the pattern above.

## Claude Desktop manual checklist (~5 min)
Paste this yourself into `~/Library/Application Support/Claude/claude_desktop_config.json` under `mcpServers` (the spike never edits it). Use the absolute uv path, because Desktop's PATH is minimal:
```json
"apps-idiom-spike": {
  "command": "/Users/example-user/.local/bin/uv",
  "args": ["run", "--quiet", "--script",
           "/Users/example-user/Workspaces/a2kay/.claude/worktrees/apps-idiom/spike/apps_idiom/server.py", "--stdio"]
}
```
1. Quit Desktop with Cmd-Q and reopen it. Settings -> Developer should show apps-idiom-spike running.
2. Help -> Troubleshooting -> Enable Developer Mode (adds a Developer menu). Cmd-Opt-I opens DevTools.
3. Prompt: "use show_entity_idiom for person/ada-quill".
   - Read the grey status line at the top of the card. `first paint via _meta; app-initiated calls for it: 0` means the idiom works on Desktop. `via structuredContent` cannot happen here (we send none). `via fallback idiom_render call ... 1` means Desktop strips `_meta` too.
   - Ask Claude "what exactly did show_entity_idiom return?" It should quote only the summary sentence, with no HTML.
4. In the card, click "Glass Lighthouse". The card should switch with no new chat message. Type a note and press Enter. It should appear once.
5. Prompt: "use show_form_probe". Wait about 2 s for the auto tests, then:
   - Click field B and press Enter. Click field D and press Enter. Type in field F and press Enter.
   - Read the fingerprint table: `allow-forms (native submit event fired)` true/false, `origin` (expect `https://<hash>.claudemcpcontent.com`), localStorage.
   - Read the Results column. Expect E and F = yes either way. A, B, C and D are yes only if allow-forms is granted. F's calls should equal Enter presses + 1.
   - Optional: "Try window.open" (allow-popups) and "Try confirm()" (allow-modals). "Post results to chat" sends the tables as a chat message.
6. The authoritative check: in DevTools, Elements, find the tool-call element. Inside it is an iframe nested inside another iframe; the app is the inner one. Copy the `sandbox` attribute of both iframes into this file.
7. If nothing renders, note the Desktop version and check `~/Library/Logs/Claude/mcp*.log` for `resources/read ui://spike/entity-idiom.html`. If the card is blank but the read happened, suspect the ~440 KB resource or the CSP.
8. Afterwards, remove the `apps-idiom-spike` entry yourself.
