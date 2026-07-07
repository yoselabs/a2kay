## Context

a2kay exposes a frozen 11-tool MCP surface across six routers (Ontology, Entity, Graph,
Admin, Meta, Search); the ≤6-router cap is full, so any new agent-facing verb must land
on an existing router. `MetaRouter` (slug `meta`) is the "meta about the tool" router —
it already owns `intro` (the discovery handshake) and `write_context_overlay` (a
non-entity fixed-path write). Two existing mechanisms are the building blocks for
feedback:

- **`AuditStore`** (`services/audit_store.py`) — append-only DuckDB, one row per verb
  invocation, carrying `ts`, `instance`, `principal`, `verb`, `result`, `latency_ms`,
  `trace_id`. Queryable via `AuditStore.query(...)`.
- **Indexer-skipped vault files** — `*.distilled.md` overlays live in the vault and are
  git-committed, but the graph indexer and search index deliberately skip them. The
  context overlay already lives under `.a2kay/` (`.a2kay/context.distilled.md`).

There is no per-conversation `session_id`; `trace_id` is a fresh UUID per verb call.

## Goals / Non-Goals

**Goals:**
- One in-band write verb an agent/user calls the moment something is unhandy.
- Feedback is durable, portable, diffable, and reviewable — markdown-in-git.
- Feedback never pollutes the knowledge graph, search, `intro`, or stats.
- Each report carries an auto-attached trail of what happened just before it.
- A portable envelope so the *pattern* is reusable by other MCP servers later.
- A minimal retrieval path (rung 1: list the folder).

**Non-Goals:**
- No deployed/shared feedback platform (rung 3).
- No digest/triage/auto-PR automation (rung 2).
- No real `session_id` (recent-window correlation is the substitute).
- Feedback is not an ontology kind; no indexing, no backlinks, no `graph.query` over it.
- No cross-instance aggregation.

## Decisions

### D1 — Separate write verb on `MetaRouter`, not an ontology entity
`meta.feedback` is a `@a2kit.write()` verb (on the MCP surface) beside `intro`.
**Why not an entity:** feedback is meta-commentary about the *tool*, not the user's
knowledge. Making it a kind would surface it in `intro`, search, and graph stats and
would require ontology machinery it doesn't need. **Why `MetaRouter`:** the ≤6-router
cap is full and this is semantically "meta about the tool." *Alternative rejected:* a
7th router (breaks the cap); a generic `note` kind with a tag (pollutes the graph,
wrong consumer).

### D2 — Sink = indexer-skipped markdown at `.a2kay/feedback/<ts>-<slug>.md`
Feedback is written as one markdown file per report: YAML frontmatter carries the
structured envelope, the body carries the prose + embedded audit trail. The directory
is excluded from graph indexing and search, exactly like `*.distilled.md`.
**Why markdown-in-git over a DuckDB sidecar (the `AuditStore` shape):** feedback is
low-volume, qualitative, and *wants* to be reviewed, diffed, and turned into a PR —
git is the right substrate and transport. DuckDB fits the high-volume uniform audit
log, not this. **Why `.a2kay/`:** that dir is already a2kay's committed namespace inside
the vault (context overlay, ontology, templates), so feedback travels with the vault and
is git-committed with no new plumbing. *Alternative rejected:* DuckDB `feedback.duckdb`
(not diffable, not PR-able, derived-root files are never committed); a top-level
`Feedback/` folder (reads like user content, invites entity-fication).

### D3 — Auto-correlated recent-window audit trail
At write time the verb reads the last N `audit_log` rows within a recent time window
(default: last ~2 min or last ~20 rows, whichever is smaller) for the current `instance`
and embeds them into the feedback body as a compact table. **Why a time window, not
`trace_id`:** `trace_id` identifies only the single feedback call, not the agent's
preceding activity; there is no session id to join on. **Why include it at all:** it
turns a bare complaint into annotated telemetry — the "raw data / story" without asking
the agent to reconstruct it. *Alternative rejected:* require the agent to pass the trail
(unreliable, redundant with the audit log); wait for a real `session_id` (blocks the
whole feature on a larger change).

### D4 — Portable envelope with `source_tool`
Frontmatter fields: `situation`, `friction`, `suggestion?`, `kind`
(`ux`|`bug`|`gap`|`confusion`, default `ux`), `source_tool` (default `"a2kay"`),
`instance`, `a2kay_version`, `ts`. **Why `source_tool` now:** it's the one bit of
foresight that makes the pattern reusable — when a second MCP adopts it (or a platform
drains many folders), rows already know their origin. The rest of the platform is
deliberately not built (non-goal).

### D5 — Retrieval rung 1 = CLI-only `admin.feedback_list`
A `@a2kit.read(surfaces=("cli",))` verb on `AdminRouter` filters the folder by `kind`,
`source_tool`, and `since`, mirroring how `audit_store.query` is exposed CLI-only.
**Why CLI-only:** retrieval is an operator/dev activity (Robin reviewing friction), not
an agent activity. *Alternative rejected:* an MCP read verb (agents don't consume
feedback in this change; that's rung 2).

### D6 — Advertise via the connect-time pitch
The FastMCP connect instructions (`_INTRO_PITCH`, `app.py`) gain one line telling agents
to call `meta.feedback` when something is unhandy. **Why the pitch, not the `intro`
result body:** the pitch is the cold-start channel every agent sees; the `intro`
kind-menu from `lean-ontology` is about kinds, not verbs. Keeping it in the pitch also
avoids adding a section to `IntroResult`.

## Risks / Trade-offs

- **Vault pollution across users** — `.a2kay/feedback/` travels with whichever vault is
  loaded, so an end-user's vault would accumulate a2kay's dev feedback. → Acceptable
  now: a2kay is single-user dogfooding, `.a2kay/` is already the tool's namespace, and
  the rung-3 platform drains the folder later. Revisit at multi-tenant/remote exposure.
- **Audit trail leaks sensitive args** — the embedded rows could carry identifiers. →
  The audit log already redacts bodies/frontmatter (`args_redacted`); feedback embeds
  the same redacted rows, no new exposure. Do not add un-redacted context.
- **Agents never call it** — a verb nobody uses is dead weight. → The connect-pitch
  advertising (D6) plus a clear docstring are the mitigation; adoption is observable in
  the audit log (`verb="meta.feedback"`), which itself becomes rung-2 signal.
- **Frozen-surface test churn** — growing 11 → 12 is a deliberate, one-line change to
  `_FROZEN_MCP_TOOLS`/`_FROZEN_LEAVES`; the invariant test still guards drift after.
- **Filename collisions** — two reports in the same second. → Slug + a short suffix
  (counter or first chars of a content hash) keeps filenames unique; no clock/random
  in test paths.

## Migration Plan

Additive only — no migration, no rollback data concern. New verb, new service, new
directory; nothing existing changes shape. If reverted, delete the verb + service and
restore the 11-tool frozen set; any `.a2kay/feedback/*.md` already written stay as inert
markdown. Ship behind no flag (the surface freeze is the gate: the invariant test must be
updated in the same change).

## Open Questions

- **Trail window size** — last-N-rows vs last-N-seconds vs both; tune the default once
  real reports exist. Not blocking (D3 sets a sane default).
- **`kind` taxonomy** — `ux`|`bug`|`gap`|`confusion` is a first guess; may collapse or
  grow once rung-2 clustering runs. Kept as a free-ish string with a validated default,
  not a hard enum, to avoid churn.
