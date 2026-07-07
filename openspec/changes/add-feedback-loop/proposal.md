## Why

a2kay is mission-critical and early — it should evolve from use, but today there is no
in-band way for an agent (or the user) to report friction ("this verb was unhandy /
this response was confusing / this was missing") at the moment it is felt. That signal
is the missing *input edge* of the a2sdlc self-improving loop: a2sdlc can already
improve a2kit, yet nothing tells it what actually hurts during real work.

## What Changes

- Add a `meta.feedback` **write verb** on the existing `MetaRouter`, exposed on the
  agent MCP surface. It captures a qualitative report (`situation`, `friction`,
  optional `suggestion`, `kind`) plus a portable `source_tool` field.
- **Auto-correlate** each report with a recent time-window of `audit_log` rows, embedded
  into the stored feedback as the "story / raw data" — the agent supplies the qualitative
  half, the verb supplies the quantitative trail. (No real `session_id` exists today;
  `trace_id` is per-call, so this is a recent-window grab, not session-threading.)
- **Persist feedback as indexer-skipped markdown** at `.a2kay/feedback/<ts>-<slug>.md`
  inside the vault — git-committed, diffable, agent-readable — but **NOT** an ontology
  entity. Same treatment as `*.distilled.md` overlays: no graph, search, `intro`, or
  stats pollution. This resolves the tool-vs-entity fork: separate tool, in the vault +
  git, not a kind.
- Add a CLI-only `admin.feedback_list` read verb (mirrors `audit_store.query` exposure)
  so the folder can be filtered/reviewed without hand-globbing. Retrieval rung 1.
- Advertise the verb at connect time so agents know to reach for it when they hit
  friction (extend the discovery connect-pitch).
- Grow the frozen MCP surface from 11 → 12 tools (add `meta_feedback`); update the
  surface-invariant test.

## Capabilities

### New Capabilities
- `feedback-loop`: the `meta.feedback` write verb, its envelope schema (`situation`/
  `friction`/`suggestion`/`kind`/`source_tool`/`instance`/`version`/`ts`), the
  indexer-skipped `.a2kay/feedback/` markdown sink, the auto-correlated audit trail,
  and the CLI `admin.feedback_list` retrieval path.

### Modified Capabilities
- `mcp-surface`: the frozen agent surface adds a 12th tool, `meta_feedback` (write).
- `discovery-handshake`: the connect-time pitch tells agents to report friction via
  `meta.feedback`.

## Impact

- **Code**: `routers/meta.py` (new `feedback` verb + `tools` tuple), `routers/admin.py`
  (new CLI `feedback_list`), `routers/responses.py` (`FeedbackResult` response model),
  new `services/feedback_store.py` (write-markdown + list + recent-audit-window join),
  `core/layout.py` (feedback dir path), `app.py` (connect-pitch text, DI wiring).
- **Tests**: `tests/test_mcp_surface_invariant.py` (11 → 12 frozen tools), new
  `tests/services/test_feedback_store.py`, `tests/routers/test_meta_feedback.py`.
- **Dependencies**: none new — reuses the existing `AuditStore` (read side) and
  `frontmatter_io` write path. Indexer skip reuses the existing `*.distilled.md`-style
  exclusion mechanism; feedback files must be excluded from graph/search indexing.
- **Sequencing**: lands after `lean-ontology` archives (shares no code but reuses its
  `intro` advertising channel; avoids a merge race on `routers/meta.py`).
- **Out of scope (non-goals)**: no deployed/shared feedback platform, no digest/triage/
  auto-PR automation, no real `session_id`. Those are the rung-2/rung-3 maturation steps
  tracked in `docs/design/feedback-loop.md`.
