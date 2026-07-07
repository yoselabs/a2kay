# Feedback loop — brief proposal (future)

Status: **parked / future** (2026-07-06). Not scheduled. Lands *after* `lean-ontology`
archives, since it reuses that change's `intro` kind-menu / `when_to_use` channel to
advertise itself to agents.

## Problem

a2kay is mission-critical and early — it *should* evolve from use. Today there is no
in-band way for an agent (or the user) to say "this verb was unhandy / this response
was confusing / this was missing" at the moment friction is felt. That signal is the
missing **input edge** of the a2sdlc self-improving loop: a2sdlc can already improve
a2kit, but nothing tells it *what hurts*.

## Shape

A single write verb, `meta.feedback`, on the existing `MetaRouter` (the "meta about
the tool" router where `intro` lives — a new router is impossible under the ≤6 cap,
and this is its natural home). It becomes the 12th agent-visible MCP tool (update the
frozen-surface invariant when it lands).

```python
@a2kit.write()            # ON the MCP surface — agents must reach it when they hit friction
@audited("meta.feedback")
@serialized_write
async def feedback(self, *, situation: str, friction: str,
                   suggestion: str | None = None, kind: str = "ux") -> FeedbackResult: ...
```

- **Sink = markdown files in the vault, git-committed, but INDEXER-SKIPPED** —
  `.a2kay/feedback/<ts>-<slug>.md`. Same treatment as `*.distilled.md` overlays:
  durable, portable, diffable, agent-readable via plain reads + `git log` — but *not*
  an ontology entity, so it never pollutes the graph, search, `intro`, or stats.
  This resolves the "separate tool vs entity" fork: **separate tool, not entity**;
  "part of the KB" is satisfied by living in the vault + git, not by being a kind.
  (Chosen over an `audit_store`-style DuckDB sidecar: feedback is low-volume,
  qualitative, and *wants* to be reviewed/diffed/PR'd — markdown-in-git fits that
  data shape; DuckDB fits the high-volume uniform audit log, not this.)
- **Auto-correlated trail** — the agent supplies the qualitative half
  (situation/friction/suggestion); the verb attaches the quantitative half by reading
  a recent time-window of `audit_log` rows and embedding them as the "story / raw
  data." NOTE: a2kay has no real `session_id` today (`trace_id` is a fresh UUID *per
  verb call*, not per conversation), so the correlation is a recent-window grab, not
  true session-threading. A real `session_id` is a separate, larger change — a
  `[[future]]` marker, not a blocker here.

## Genericity — staged, contract-first

Today a2kay-only; the *pattern* is reused by other MCP servers later. Only one thing
needs foresight now: the **envelope/frontmatter schema**
(`situation`/`friction`/`suggestion`/`trail`/`source_tool`/`version`). The
`source_tool` field is the seam — when a second MCP adopts the pattern (or a platform
drains many folders), rows already know their origin. Do **not** build a shared
deployed platform now; leave the seam, keep the sink local.

## Retrieval — maturation ladder (only rung 1 is in scope)

1. **Read the folder (in scope).** An agent/CLI lists `.a2kay/feedback/*.md`; git is
   the transport, `git log` is the trail. Whole MVP.
2. **Digest agent (future).** A scheduled job clusters/ranks feedback into a weekly
   "top friction" report. Where "agents process feedback" begins, cheaply.
3. **Platform (longer-horizon).** Drain folders → deployed store → triage agent →
   OpenSpec change → PR. The a2sdlc self-improving loop's input edge, finally wired.

## Non-goals (this proposal)

- No deployed/shared feedback platform (rung 3).
- No digest/triage/auto-PR automation (rung 2).
- No real `session_id` (recent-window correlation is the substitute).
- Not an ontology kind; no graph/search indexing of feedback.

## Open decision (settle before writing an OpenSpec change)

**Where the folder lives.** `.a2kay/feedback/` travels with the *user's* vault — right
for Robin's dogfooding, but means an end-user's vault would accumulate a2kay's dev
feedback. Alternative: write into a2kay's own repo. Decide when this is picked up.
