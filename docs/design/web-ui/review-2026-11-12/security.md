# Security review: web UI and owner API (2026-11-12)
Scope: `transport/owner_api.py`, `transport/ui_static.py`, mount `serve.py:500`, `mcp/server.py:497`, `ui/*.js`, ADR 0103/0082, 68d0fd1d.
PROVEN = traced in code (nothing run live). SUSPECTED = needs a runtime check.
ADR 0103 item 7 records the owner's choice of no Host/Origin check; F1-F3 argue against it.
| id | sev | status | title |
|----|-----|--------|-------|
| F1 | P0 | PROVEN | `/api/*` and `/ui/*` sit outside Host/Origin protection: DNS rebinding reads the vault |
| F2 | P1 | PROVEN | container binds 0.0.0.0, no auth, no Host check; `A2KAY_AUTH` is now a silent no-op |
| F3 | P1 | PROVEN | `sensitive: private` opt-in needs no consent over the owner API |
| F4 | P1 | PROVEN | read-only is a decorator hint; no test pins the mounted verb set |
| F5 | P2 | PROVEN | any content-type accepted: cross-site simple POST needs no preflight |
| F6 | P2 | PROVEN | costly read verbs (git ls-remote, validate, search) open to any caller |
| F7 | P2 | PROVEN | disclosure: absolute paths, raw exception text |
| F8 | P2 | PROVEN | principal is `mcp:unknown`, never `ui` |
| F9 | P2 | PROVEN | XSS guard is a substring grep; vendored markdown-it unpinned, no licence text |
| F10 | P2 | SUSPECTED | `decodeURIComponent` outside the try in `route()` |
| F11 | P2 | PROVEN | stale docs (`A2KAY_AUTH`, "token gate") |
Counts: P0 1, P1 3, P2 7. No XSS, no path traversal, no reachable write verb.

## (1) Protection after the token removal
Stack at `serve.py:500`: `UiStatic(ResponseOnce(OwnerApi(http)))`. `http` carries `host_origin_protection=True`
(`serve.py:494`) but `OwnerApi.__call__` (`owner_api.py:46-48`) and `UiStatic` answer `/api/*` and `/ui/*` themselves and
never forward, so the guard never sees them. 68d0fd1d added the guard to the CLI endpoint (`serve.py:182`) and left the
surface that holds the vault contents without one.
**F1 (P0)** DNS rebinding. Where: `owner_api.py:46-60`, `serve.py:500`. Scenario: daemon on `127.0.0.1:7842`; owner opens
`evil.example`, whose DNS flips to 127.0.0.1; the page POSTs `/api/graph_query`, then `entity_read` per ref,
`entity_attachment`, `search_search` (same-origin to its own name, `Host: evil.example`), and exfiltrates. Nothing reads `Host`.
Fix: one ASGI guard around `UiStatic` and `OwnerApi`: refuse `Host` not loopback / bound address /
`A2KAY_ALLOWED_HOSTS` (reuse `agent_surface.allowed_hosts` and fastmcp's matcher, `fastmcp/server/http.py`), refuse `Origin`
present and not matching `Host`, refuse `Sec-Fetch-Site: cross-site`. Test: scenario with `Host: evil.example` expects 403.
**F2 (P1)** Where: `Dockerfile:112` (`--host 0.0.0.0`), `serve.py:381`, `compose.yml:3` (overlay adds ports). Scenario:
overlay publishes the port; any LAN host runs `curl -XPOST host:8000/api/entity_read -d '{"ref":"..."}'`; no Host
spoofing needed. `A2KAY_AUTH` is gone (ADR 0066:83; `grep A2KAY_AUTH src` is empty) so `=network` does nothing, silently.
`refresh-conventions.md:11,65` still says the gateway login is the boundary. Fix: refuse a non-loopback bind unless
`A2KAY_ALLOWED_HOSTS` (or an explicit `A2KAY_TRUSTED_PROXY=1`) is set; log a warning at `serve.py:390`; apply F1's guard
on 0.0.0.0 with the allowed list; fix the docs.
**F5 (P2)** Where: `owner_api.py:84-90` (`json.loads` on any body), no `Access-Control-*` in `_reply`. A site can send
`fetch(url,{method:"POST",mode:"no-cors",headers:{"content-type":"text/plain"},body:"{}"})`: simple request, no
preflight, the verb runs; the reply is unreadable (no CORS, good). Gain for the attacker is F6 cost only. Fix: 415 unless
`content-type` starts `application/json` (the UI's `app.js:19` already sends it); keep CORS absent.

## (2) Verbs on the owner API; is read-only enforced?
Mounted = `"api" in expose` and `hints.read_only` (`mcp/server.py:505`). From the decorators, 25 verbs: `entity_read`,
`entity_attachment`, `meta_intro`, `search_search`, `ontology_list_types`, `ontology_ui`, `admin_health`,
`admin_history_status`, `admin_instance_info`, `admin_list_jobs`, `admin_job_status`, `graph_backlinks`,
`graph_broken_refs`, `graph_contains`, `graph_contained_in`, `graph_edges`, `graph_recent`, `graph_activity`,
`graph_overview`, `graph_kind_links`, `graph_walk`, `graph_query`, `graph_validate_vault`, `graph_doctor`, `graph_pending`.
Checked as NOT mounted: `create`, `update`, `delete`, `feedback`, `write_distilled`, `write_projection`, `review`,
`admin_run_job`, `reindex`, `reconcile`, `sync`, `history_push`, `export_vault`, ontology writes, every CLI-only verb.
**F4 (P1)** Read-only holds today but by convention. Where: `mcp/server.py:505`; `tests/transport/test_owner_api.py:41`
tests a fake `["entity_read"]` list; the feature checks one write verb (`entity_create`). Failure: someone adds
`@verb.read()` (default surfaces = cli, api, mcp) to a verb that does more than read, or edits a hint; it is on the API at
the next start. The backstop `write_scope.py:94` stops only vault writes through the scope, not git calls, audit rows,
model spend, or file reads. Fix: unit test builds the real `owner_api(c)[1]` and asserts equality with a literal allowlist
(the 25 above), so a new verb needs a deliberate edit; plus a scenario that posts every non-allowlisted router verb and
expects 404.
**F6 (P2)** `admin_health` runs `history_report(check_push=True)` (`admin.py:203`) which does `git ls-remote` against the
vault remote with the owner's credentials per call (`git_porcelain/porcelain.py:190`); `graph_validate_vault`,
`graph_doctor` and `search_search` (embeds the query) are heavy; each call writes an audit row. A looped no-cors POST
pins CPU, hammers the remote, grows the audit log. Fix: `check_push=False` on this surface, cache health a few seconds, a
semaphore of 2 on heavy verbs.

## (5) Sensitivity (ADR 0077) and principal
**F3 (P1)** Where: `owner_api.py:61-67` forwards the body untouched; `services/consent.py:58-60` grants `private` to any
non-job caller with no prompt. With sensitivity on, an F1/F2 caller sends
`{"ref":"person/x","sensitive":{"level":"private","reason":"x"}}` and gets private content. `restricted` is refused
(`consent.py:85`: no session can elicit): the good half. ADR 0103 item 4 says the UI sees what the owner's call sees; the
API gives more than normal visibility to anyone. The UI never needs the opt-in. Fix: drop or reject `sensitive` (and
`refs[].sensitive`) in `OwnerApi`; the surface stays at normal visibility. SUSPECTED, untraced: whether aggregate verbs
(`graph_overview`, `kind_links`, `activity`, `recent`, `walk`) filter private titles and counts; `instance_info` counts at FULL
(`admin.py:269`), counts only. With sensitivity off (the default) everything is visible anyway.
**F8 (P2)** `internal.call_tool` runs in a `Context` with no session, so `audit_middleware.py:121-128` resolves name
"unknown", principal `mcp:unknown`; `UI_PRINCIPAL` needs clientInfo `a2kay-ui`, which this path cannot carry. UI traffic and
an attacker are one audit identity. Fix: enter an explicit `Call(principal="ui")` in `OwnerApi`; test the audit row.

## (3) XSS and injection in `ui/*.js`
None exploitable. PROVEN safe:
- No `innerHTML`, `outerHTML`, `insertAdjacentHTML`, `document.write`, `eval`, `new Function`, `srcdoc` outside the vendored file.
- Vault strings reach the DOM by `createTextNode` / `append(string)`; `setAttribute` keys are literals in `el()`
  (`app.js:26`), `svg()` (`app.js:594`) and `draw()` (`markdown.js:146`). Data-bearing values: `href="#/e/${ref}"`,
  `title`, class suffixes (`fact-${tone}`): no script path.
- `markdown.js`: `html:false`, `linkify:false`; hrefs must match anchored `SAFE_HREF` (`https?:|mailto:|#`), so
  `javascript:`, `data:`, `vbscript:` and tab-prefixed forms render as text plus the visible address
  (`test_markdown.py:54-55`). Images become links or text, never `<img>` (no tracking pixel; CSP blocks one anyway).
  Wikilink targets must match `^[a-z_]+/\S+$`, prefixed `#/e/`. External links get `rel=noopener noreferrer target=_blank`.
**F9 (P2)** `tests/ui/test_app.py:19-26` greps seven names. Misses: `node["inner"+"HTML"]`,
`setAttribute("href"|"src"|"onclick"|"style", vaultValue)`, `el(..., {href: userValue})`, `location = x`, `window.open`,
`eval`, `new Function`, `import(`, `createElement("script")`, a data-derived attribute key. A comment containing the word
fails it (noise), real indirection passes. Vendored `ui/markdown-it.js`: header claims markdown-it 14.1.0 (MIT), esbuild 0.25.0;
sha256 `5f26095a...61c8`. A grep of the body found no `fetch`, `XMLHttpRequest`, `eval`, `new Function`, `document.`,
`window.`, `WebSocket`, `sendBeacon`. But: no hash is pinned in any test; `markdown-it` and `esbuild` are not in
`package.json` (Tailwind only), so the recipe is not reproducible and CI cannot diff against the npm tarball;
`--legal-comments=none` dropped the MIT notice and none is shipped. The test asserts two header strings.
Fix: AST walk via the node harness (`tests/ui/_node.py`) forbidding those identifiers and non-literal values for
`href|src|srcdoc|on*|style`; pin the sha256 in a test; add both packages to `devDependencies` with a `just ui-vendor`
rebuild-and-diff; ship `markdown-it.LICENSE` in `ui/`.
**F10 (P2, SUSPECTED)** `app.js:951` decodes `location.hash` before the `try` at 952: `#/%E0%A4%A` throws, view unchanged. Self-inflicted. Move it inside the `try`.

## (4) Path traversal and file reads
`ui_static.py:62-68` serves a name only if its suffix is in `TYPES`, it has no `/` or `\`, and `is_file()`. ASGI gives the
decoded path, so `%2e%2e%2f` arrives as `../x` and fails; `..` has an empty suffix; `.JS` misses `TYPES`; a NUL makes
`is_file()` false. Tests at `test_ui_static.py:55-65`. No finding. `entity_attachment` takes ref and name, resolved
inside the entity's attachment store; no path argument (`file_path` is write-side and withheld off-host). Residual: every
`.js/.html/.css/.svg` in `ui/` is served, including `tailwind.css` source: harmless.

## (6) CORS, CSP, headers
CORS: none (good); preflights get 404/405. CSP on `/ui/*` only (`ui_static.py:34`): `default-src 'self'; img-src 'self'
data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'`, plus `nosniff`: strong. Gaps: no `Referrer-Policy`, no
`Cross-Origin-Resource-Policy`, no `Permissions-Policy`; `/api/*` replies have `no-store` but no `nosniff`. Add `nosniff` and
CORP `same-origin` in `_reply`; `Referrer-Policy: no-referrer` on the UI.

## (7) Information disclosure
**F7 (P2)** `admin_instance_info` returns absolute `vault_root` and `derived_root` (`admin.py:268-269`); the UI uses only
`node_count`. `mcp/server.py:515` returns `str(exc)` for every `ToolError` and `FastMCP(...)` at `:506` leaves
`mask_error_details` unset, so a `FileNotFoundError` or sqlite error comes back verbatim in a 400. The 404 echoes the verb with
`!r` (JSON, no XSS) and 404 vs 405 reveals which names exist. No stack traces leave the process (`app.js:972` shows
`error.message` as text). Fix: drop the two paths on this surface; `mask_error_details=True` and a generic message for
non-domain errors.
**F11 (P2)** `ui_static.py:5-8` still says "ahead of the token gate" and "token in the request header";
`refresh-conventions.md:11,65` still names `A2KAY_AUTH=network`. Fix with F2.
