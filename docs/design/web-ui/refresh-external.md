# External refresh, 2026-11-08 (delta since 2026-10-05)

Baseline: `docs/research/mcp-apps-as-web-ui.md`, `docs/research/spikes/*.md`. Primary sources only.
Dates are as shown on each source page; where a page omits the year it is inferred.

## 1. ext-apps / spec

- Only release since 10-05: ext-apps v2.0.4, 27 Oct. "No changes to the library API"; no sandbox, CSP or
  allow-forms note. Example-server tool renames only (`get-document-info` -> `get_document_info`; pdf-server
  collapses 13 tools into one `interact`). https://github.com/modelcontextprotocol/ext-apps/releases (fetched 2026-11-08)
- Spec: no revision newer than 2026-01-26 found; the draft is still `specification/draft/apps.mdx`.
  https://github.com/modelcontextprotocol/ext-apps/blob/main/specification/draft/apps.mdx (2026-11-08)
- Draft text, sandbox: "The iframe MUST have the following sandbox flags: `allow-scripts`, `allow-same-origin`."
  `allow-forms` is NOT in the spec's required set (same URL). Whether Claude adds it: not found (no doc, no issue).
- Draft text, app-only tools: "Host MUST NOT include tools in the agent's tool list when their visibility does not
  include `model`" and "Host MUST reject `tools/call` requests from apps for tools that don't include `app`."
  This is the spec; Claude's enforcement: not found.
- Draft text, approval: no user approval required for app tool calls; proxied messages "could" be subject to it
  (same URL). Claude behaviour: see section 2.
- Open issues still open: #696 (Desktop strips `structuredContent` from `ui/notifications/tool-result`; opened
  2026-07-07, last comment 2026-10-21, no maintainer reply, no fix; the host's `tools/call` proxy still returns full
  `structuredContent`, so re-calling the tool from the view works) https://github.com/modelcontextprotocol/ext-apps/issues/696 ;
  #761 (sandbox proxy ignores `_meta.ui.csp`, opened 2026-08-28); #671 (UI not rendering in Desktop/claude.ai,
  opened 2026-05-27, 24 comments). Issue list: https://github.com/modelcontextprotocol/ext-apps/issues (2026-11-08)
- `_meta` forwarding: #646 (basic-host not forwarding tool-result `_meta`) cited in #696; Claude's behaviour: not found.

## 2. Claude surfaces

- Claude Code (CLI): does not render. Anthropic quickstart: "Claude Code calls the tool as text and doesn't render
  the UI." Also: a tool that returns `structuredContent` reaches Claude Code as that JSON string, not the `content`
  text. https://claude.com/docs/connectors/building/mcp-apps/quickstart.md (undated, fetched 2026-11-08)
- Desktop Code tab: UNVERIFIED. A search snippet attributed to the Desktop changelog (2026-10-27, Claude Code
  2.1.309) says the Code tab got "interactive MCP app widgets in the conversation". The changelog page I fetched
  (https://claude.com/docs/cowork/changelog, 2026-11-08) shows no such entry for 10-27 or 10-29, and its page text
  was truncated at 100k of 269k chars. Treat as a lead to confirm by hand, not a fact.
  Claude Code changelog 2.1.319 (2026-11-06): no MCP Apps entry visible, but 1.1M chars, only 100k read.
  https://code.claude.com/docs/en/changelog
- Local stdio servers DO render in Desktop: Anthropic's getting-started page runs example apps via
  `claude_desktop_config.json` (`npx ... --stdio`), user clicks Allow / Always allow to display the app.
  https://claude.com/docs/connectors/building/mcp-apps/getting-started.md (undated). This reverses the baseline
  note that localhost HTTP fell back to text only for URL connectors: claude.ai/URL connectors connect from
  Anthropic's infrastructure, so `localhost` is unreachable (quickstart URL above).
- `ui.domain` is unavailable for local stdio connectors ("local connectors have no URL to hash").
  https://claude.com/docs/connectors/building/mcp-apps/troubleshooting.md (undated)
- Troubleshooting page: inner iframe nested in an outer iframe; tool results over ~150,000 chars are written to the
  code-exec sandbox and the app never hydrates (claude.ai + Desktop); app-initiated `callServerTool` is the
  documented way to load more data; tool calls from the app are proxied through Claude's backend (same URL).
- Desktop/Cowork changelog, MCP-app items (https://claude.com/docs/cowork/changelog, 2026-11-08):
  - v2.42304.0 (2026-10-15): "Fixed tool approval prompts staying hidden behind a full-screen MCP app after the
    chat preview was closed." => approval prompts exist for tool calls around MCP apps.
  - v3.6556.1 (2026-10-22, Cowork): MCP tools whose server marks them as needing a person to ask: asked only on
    the in-app card; no Allow button in notifications; scheduled tasks skip those calls.
  - v4.23118.0 (2026-11-05, 3P): live artifacts calling an unapproved connector tool now ask the person to allow it.
  - v4.16336.0 (2026-11-03): Cowork HTML/SVG file previews drop alert/confirm/print dialogs. Not about MCP apps.
- allow-forms in Claude's iframe: not found. Only way to know is probe in Desktop dev tools (Help > Troubleshooting >
  Enable Developer Mode, inspect the inner iframe `sandbox` attribute; troubleshooting URL above).
- Cowork rendering MCP Apps: not found.

## 3. htmx

- v4.0.1 released 2026-11-01 (Latest); v4.0.0 2026-08-28; v2.0.11 also 2026-11-01. 4.0.1 notes: "implicitInheritance no
  longer inherits verbs, `hx-action` or `hx-trigger`"; timing fixes for `htmx:load` under `htmx-2-compat`.
  https://github.com/bigskysoftware/htmx/releases (2026-11-08)
- `ctx.fetch`: not found in the 4.x docs I could read (llms-full.txt, first ~100k of 102k chars; the extension
  authoring guide). Documented: `detail.ctx.request` (action, method, headers, body, validate, abort, signal),
  `ctx.response`, hooks `htmx_config_request` ("Configure request before sending") and `htmx_before_response`
  ("After fetch, before body consumed"), event `htmx:before:request` ("immediately before the fetch() call").
  No documented way to replace the transport; no stability labels on any hook.
  https://four.htmx.org/docs/extension-authoring-guide , https://four.htmx.org/llms-full.txt (2026-11-08)
  Baseline "ctx.fetch hook" therefore needs re-verification against htmx source before D1a relies on it.
- Essays: nothing on this since 2026-09-21; newest relevant is "Hypermedia Friendly MCP App Architecture", 2026-03-18.
  https://htmx.org/essays/

## 4. FastMCP / mcp SDK

- FastMCP releases (https://github.com/PrefectHQ/fastmcp/releases, 2026-11-08): 3.x line ends at v3.4.11 (2026-10-20,
  certifi + auth backports); 4.x exists: v4.1.2 (10-20, component authorization after transforms, OAuth issuer
  binding), v4.1.6 (11-03, latest), v4.2.0a3 pre-release (11-03, skills API).
  Our pin 3.4.4 is 7 patch releases behind its line, incl. security fixes.
- MCP Apps / `ui://` / app-only tools: no mention in any release page entry I could read. Prefab renderer
  resources are mentioned (4.2.0a1); relation to `ui://` unclear. Not found = no announced MCP Apps change.
- Breaking, 4.x: skills API rework; JSON Schema `const`/`enum` compared by JSON equality; `prompts/get` missing
  argument -> -32602 (4.2.0a2).
- mcp python-sdk v2.3.0 (2026-10-02): only release since 10-01; "mostly fixes"; no MCP Apps mention; v2.0.0 notes say
  MCP Apps is built in via pluggable extension APIs. `httpx2>=2.10.0` now required; invalid `x-mcp-header`
  annotation now fails at registration. https://github.com/modelcontextprotocol/python-sdk/releases

## 5. New KB UIs

Not searched in depth; nothing surfaced in the above sources that changes a decision. Not found.

## Does this change any decision in docs/design/web-ui/README.md §0?

- D1 (Design B: edit entities from inside an MCP App via tool calls): UNCHANGED. Claude Code still renders text only;
  Desktop still the only target. New facts help: local stdio apps render in Desktop (user clicks Allow), and
  app-initiated tool calls are the documented path. Risk persists: #696 means the view must not depend on
  `structuredContent` in `tool-result` (re-call via `callServerTool` or carry data in `content`/`tool-input`).
  Unverified lead: Desktop Code tab may now render widgets; confirm manually before treating Claude Code
  sessions as a render target.
- D1a (htmx probe): AFFECTED. htmx 4.0.1 is out, 4.x is the line to probe, but `ctx.fetch` is not in the docs I
  could read. Probe must check the source for a transport override; fallback is own ~80 lines of JS as already
  planned. `htmx:before:request` is cancellable and `ctx.request` is exposed, so a "cancel and re-issue as
  `callServerTool`" extension is plausible without `ctx.fetch`; untested.
- D2 (edit entities, not files): UNCHANGED. No source touches it.
- D3 (`entity.read` returns links/titles/ancestors): UNCHANGED. Backend decision. Side note: the ~150k-char
  tool-result ceiling and #696 reinforce keeping `read` payloads bounded (link cap 20 already does).
- Housekeeping, not a §0 decision: FastMCP pin 3.4.4 is behind 3.4.11 (security backports) and a 4.x line exists;
  separate bead, no MCP Apps feature gain found.

## Correction, 2026-11-08 (checked in the htmx source, not the docs)
The `ctx.fetch` hook is still in htmx 4.0.1: `src/htmx.js` v4.0.1 lines 583 and 588
(`ctx.fetch ||= window.fetch.bind(window)`, then `await ctx.fetch(ctx.request.action, ctx.request)`),
same as v4.0.0 lines 576 and 581. It is undocumented in the 4.x docs the research read, so D1a stands
but the hook is an undocumented seam: pin the htmx version and keep a test that fails if it moves.
