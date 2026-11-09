---
id: 0078
title: The web UI is a read-only, owner-only surface over the same verbs
statement: a2kay's own light web UI, served to the owner on a local address, calls only the existing read verbs and is read-only in v1; Obsidian reads the vault but is never bundled.
concerns: [server]
status: accepted
decided_by: owner
updated: 2026-11-09
---

# 0078 — The web UI is a read-only, owner-only surface over the same verbs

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
   - *Problems*: vault health (broken refs, validation), pipeline state (jobs, projection, embeddings), data quality
     (missing fields, orphans, unresolved names) and server state (version, build, watcher, index).
6. **Accepted limit:** an id-canonical link does not resolve in Obsidian. The UI does not fix that and ADR 0030 stands.

## Open (to settle in the spec)

- Which of the five views lack a verb (checked 2026-11-09). A verb mounts on `mcp` (the agent's eight), `api` (the
  wider internal surface, today lease-token gated and meant for jobs) and `cli`.
  - *Browse and search*, *board*, *asks* (the `ask` core kind): `find`, `read`, `backlinks`, `walk` and `contains`
    already serve them on `api`. No gap.
  - *Action items of calls*: no new verb. The lines are derived `action_item` rows, so `graph_query` (type
    `action_item`, status `@live`, order `-when`) lists the open ones on `api` (a scenario pins it). The per-line
    review state (confirm, dismiss, ADR 0075 d4) lives on the unmerged `codex/call-task-loop` branch; until it is
    merged every open line is unfiled, and once merged the view must hide or mark reviewed lines.
  - *Recent*: `created` and `updated` are node properties a `where` can match, but `order` accepts only declared fields
    and `id`, `title`, `type`, so no cross-kind "newest changed first". Probable gap. `audit_log` (CLI-only) and
    git history are the other sources.
  - *Problems*: vault health, data quality and server state are on `api` now (`graph_validate_vault`, `graph_doctor`,
    `admin_health`, `admin_history_status`, `admin_instance_info`, read-only, never MCP). Pipeline state
    (`list_jobs`, `job_status`, embedding progress) is still CLI-only or unchecked, and `/healthz` carries
    readiness and version.
  - *Transport*: no browser-facing HTTP surface exists, only `/healthz` and the MCP endpoints, and `api` is gated by
    a job lease token. A local, owner-token-gated HTTP surface over the `api` verbs comes before any view.
  Each gap is a verb or transport ticket ahead of its view.
- The frontend stack: a small static bundle without a heavy build chain fits "light"; not chosen.

## History
- 2026-11-09 — decided by the owner in a grill: own light web UI, served by the server, read-only first, owner only and local, Obsidian compatible but not bundled.
