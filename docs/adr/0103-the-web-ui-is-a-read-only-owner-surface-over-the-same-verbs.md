---
id: 0103
title: The web UI is a read-only, owner-only surface over the same verbs
statement: a2kay's own light web UI, served to the owner on a local address, calls only the existing read verbs and is read-only in v1; Obsidian reads the vault but is never bundled.
concerns: [server]
status: accepted
decided_by: owner
updated: 2026-11-22
---

# 0103 — The web UI is a read-only, owner-only surface over the same verbs

## Context

The value proposition lists "a web UI over the same verbs" as planned work. The owner reads the vault in Obsidian
today. Two gaps: Obsidian knows nothing of the ontology (no typed views, no live queries over kinds), and it is heavy.
The owner does not want to ship Obsidian with a2kay. Links are id-canonical `[[kind/id|name]]` with no path-link
projection (ADR 0030), so Obsidian's graph and backlinks do not resolve them; whether that is a2kay's ID scheme or
Obsidian's limit does not matter to the owner.

What the owner needs from a screen, in their words: browse and navigate; a list of what needs their attention,
meaning the action items of calls (ADR 0075) plus a Kanban board of tasks; a dashboard of problems; and recent changes
and newly added entities.

## Decision

1. **a2kay ships its own web UI, served by the a2kay server.** No Obsidian is bundled or required. The vault stays
   plain Markdown and YAML, so Obsidian remains a supported way to read it: "Obsidian compatible" means the folder opens
   and reads there. The UI is the better reader (typed, queryable, lighter), not a replacement for the files.
2. **The UI calls the same verbs and gets the same shapes as agents, the CLI and jobs.** No second read path and no
   direct index or file access. A view that needs a read no verb gives gets a verb first (a2kay-p0h0.51's concern
   about scope is met by that rule, not by a side channel).
3. **v1 is read-only, strictly.** Nothing in the UI creates, updates or deletes. The Kanban board and the action-item
   list render; no card drags and no item files. Changes go through agents, the CLI or Obsidian. The data model and the
   API are not shaped to forbid writes, so a later version adds them without redoing the model.
4. **The viewer is the owner, on a local address.** One user; the UI sees what the owner's own call sees, which follows
   the vault's sensitivity setting (ADR 0077). No accounts, roles or sharing in v1.
5. **v1 views:**
   - *Browse and navigate*: an entity with its fields, body, links and backlinks, and search.
   - *Needs my attention*: the unfiled action items of calls (ADR 0075).
   - *Board*: tasks as columns by status, view only.
   - *Recent*: recently changed and newly added entities.
   - *Problems*: all four groups are on `api` or already served. Vault health, data quality and server state:
    `graph_validate_vault`, `graph_doctor`, `admin_health`, `admin_history_status`, `admin_instance_info`. Pipeline
    state: `admin_list_jobs`, `admin_job_status`, `graph_pending` (the projection queue), and embedding progress,
    which is `/healthz` `search.coverage` (a pinned contract, ADR 0073), so it needs no verb. All read-only, never MCP.
  - *Transport*: no browser-facing HTTP surface exists, only `/healthz` and the MCP endpoints, and `api` is gated by
    a job lease token. A local HTTP surface over the `api` read verbs comes before any view (item 7: no token).
  Each gap is a verb or transport ticket ahead of its view.
6. **Superseded 2026-12-09 by ADR 0098** (a typed React app built by Vite, its build committed and served as plain files).
   What follows is the decision that held until then, kept for its reasons.
   **The frontend is a static bundle with no build step, and its own project.** Plain ES modules, one HTML page and a few
   scripts and one stylesheet, no bundler; the browser loads the files as they are. The source is the top-level `ui/`
   project (ADR 0093), not `src/a2kay/`; the wheel carries the files, the server serves them at `/ui/`, and the page
   reads through `/api/<verb>`. A page's text (bodies, titles, fields) is always built as text nodes, never as HTML.
   A framework is revisited only if a view needs one. One exception (2026-11-11): a library that does a job the UI must
   not hand-roll may be vendored as a single pinned file, built once from its release with the recipe in the file's
   header, and used only so the page still builds text nodes. The first is `markdown-it` (its tokens, never its HTML
   output) for the Markdown of a body. The stylesheet is compiled by Tailwind (2026-11-11, the owner's choice): the UI
   project's `npm run ui-css` runs Tailwind (npm, pinned exactly in `ui/package.json`, node pinned in `mise.toml`) and
   writes `style.css`, which is committed, so the server still serves plain files. Its freshness is guaranteed by the
   UI gate (rebuild, fail on diff), not by a Python test: a guarantee belongs to the software that produces it.
7. **The UI and its API carry no authentication, and refuse a page from elsewhere.** The owner decided (2026-11-10)
   that the UI asks for no token. Both are read-only. Who may reach them is the deployment's call: run a2kay
   on a local address, or behind the operator's own reverse proxy (nginx, Traefik), which protects it. They are
   guarded as the agent MCP surface is (amended 2026-11-13): one guard in front of the server's port refuses a
   `Host` that is not loopback, the bound address or a name `A2KAY_ALLOWED_HOSTS` lists (421), a browser `Origin`
   from elsewhere (403), and `Sec-Fetch-Site: cross-site` (403). The API reads at normal visibility: it drops the
   `sensitive` opt-in (ADR 0077). Neither surface carries a token (ADR 0066).

## History

- 2026-12-30: renumbered from 0078 to 0103 to resolve a duplicate id; the earlier-added decision keeps its number.
- 2026-11-09 — decided by the owner in a grill: own light web UI, served by the server, read-only first, owner only and local, Obsidian compatible but not bundled.
- 2026-11-11 — item 6: the owner allowed a vendored library for Markdown (hand-rolling it was an option, not a requirement); the page still builds text nodes from tokens. The views to build next are the epic `a2kay-d824`.
- 2026-11-11 — item 6: the owner chose Tailwind for the look (Pico was a close second and may replace it once the UI settles); a compile step for CSS only, output committed.
- 2026-11-13 — item 7 amended (a2kay-qh19): with no token, a DNS-rebound page could read the vault through `/api/`, because the API and the UI answer ahead of the MCP app's Host/Origin check. They now sit behind the same check plus a refusal of cross-site requests, and the API drops `sensitive`. Found by the web UI security review of 2026-11-12 (F1, F3, F4).
- 2026-11-17 — item 7 amended (a2kay-es7d, ADR 0089): the cross-site refusal lets a top-level `GET` navigation reach `/e/...` and the page, so a link clicked in claude.ai on the web or a phone opens the entity. Nothing else changes: the API and MCP endpoint stay refused to a page from elsewhere.
- 2026-11-20 — item 6: the owner allowed a second vendored library, `d3-force` (live layout of the graph: Barnes-Hut repulsion a hand-rolled loop does not give), pinned and built once like `markdown-it`; zoom, pan, hulls and community detection are written by hand.
- 2026-11-22 — item 6 amended (a2kay-bde0, ADR 0093): the UI moves from `src/a2kay/ui/` to its own top-level `ui/` project with its own tests and gate; `style.css` stays committed and served as plain files, but a stale one is now caught by the UI gate, and the Python test is dropped. Trigger: blueprint's node rows (types, tests, coverage, architecture, hooks) could not be met while Python tested the UI. Dropped: Python-driven node tests and a Python freshness check, since the Python gate cannot see UI coverage or types.
- 2026-11-28 — folders renamed (shelf-a0sn, ADR 0093): the top-level `ui/` named in item 6 is now `frontend/`; the Python tree moved into `backend/`.
- 2026-12-09 — item 6 superseded (ADR 0098): the owner moved the UI to a typed React stack built by Vite, with the build committed. Reason: hand-written DOM code rebuilt state, routing and server data in every page. Items 1-5 and 7 stand; item 7's guard becomes the shelf's `asgi-gate` `BrowserGuard`.
