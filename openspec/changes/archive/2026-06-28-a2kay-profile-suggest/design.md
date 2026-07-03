## Context

ADR 0016 names `profile.suggest()` as the Phase-2 promotion path: the kernel (`Profile/me.md`) is human-owned and "never silently mutated"; an agent proposes edits "from observed activity" and "the user approves via normal `entity.update`."

What already exists to reuse:
- `discovery.user_section(layout)` reads the kernel body from `Profile/me.md` (and prefers `me.distilled.md` for the read-only `user` section).
- `discovery.memory_section(layout, graph)` ranks `graph.all_nodes()` by file mtime for recency.
- `GraphStore.backlinks(target_uri) -> list[Edge]` returns the edges pointing at a target; `Edge.source_uri` identifies each referrer. `GraphStore.get_node(uri)` / `all_nodes()` resolve a `source_uri` to a `Node` (kind, id, title, path).
- `core.uri.build(kind, id_)` produces the canonical `kay://entity/<kind>/<id>` (so `build("profile", "me")` is the backlink target).
- `MetaRouter` holds `layout`, `graph`, `ontology` and already imports `discovery`; it is agent-facing (MCP) and assembles the identity `user` section.

## Goals / Non-Goals

**Goals:**
- A read-only verb returning a deterministic proposal packet (current full kernel + identity signals + guidance) for an agent to draft a kernel edit from.
- Strictly non-mutating; the application path stays `entity.update`.
- Reuse the discovery assembler pattern and the existing graph signals.

**Non-Goals:**
- Applying the edit (the user does, via `entity.update` — unchanged).
- Drafting prose inside the verb via the LLM (Option B — deferred).
- Auto-promotion / any silent kernel write (forbidden by ADR 0016).
- NER / topic clustering (no such primitive; noted as a future signal).

## Decisions

**D1 — Deterministic assembly, no LLM in the verb (Option A). [the crux]**
`suggest_profile` makes no LLM call. It gathers the current kernel + identity signals and returns them; the in-loop agent (claude.ai / claude-code, already an LLM) drafts the proposed prose, shows the user, and applies via `entity.update`.
- *Why:* deterministic + fast + testable (same vault state → same packet, exactly like `intro`); no slow subprocess in the MCP request path; no claude-calling-claude recursion; consistent with the regen/intro split (LLM work lives in jobs, read surfaces assemble). ADR 0016's "user approves via entity.update" already implies the agent mediates the draft.
- *Alternative — Option B (verb shells out to `claude -p` to draft the exact kernel body/diff):* rejected for v0.1. It puts a 10-60s subprocess inside a request, recurses when the caller is claude, and introduces LLM-in-verb (today only jobs call the LLM, via `ctx.llm`). Recorded as a future "turnkey draft" enhancement, gated on demand.
- *User-facing note:* if the user prefers a turnkey "here's the exact edit, approve?" UX over "here's the evidence, agent drafts," that is Option B — flagged for redirection before apply.

**D2 — Home on `MetaRouter`, not `EntityRouter`.**
Canonical verb `meta_suggest_profile` (`@a2kit.read()`, all-surfaces, agent-facing).
- *Why Meta:* it is the agent-facing identity/discovery surface and already assembles the `user` section from the same kernel + backlink signals via `discovery`; co-locating keeps the assembler helpers in one place and `EntityRouter` purely generic CRUD.
- *Why not Entity:* though it owns the `profile/me` entity and the `entity.update` the user applies with, adding a profile-specific verb bloats the generic CRUD surface. The proposal points the agent at `entity.update` by name in its `guidance`, so the two-router split stays legible.
- *No new ProfileRouter:* we are at the ≤6 top-level router cap (S5).

**D3 — Assembler helper in `discovery.py`; thin router verb.**
Add `discovery.profile_suggestion(layout, graph) -> ProfileSuggestResult` next to `user_section`/`memory_section`; the verb just calls it (mirrors how `intro` delegates). Keeps MetaRouter thin and the assembly unit-testable without a router.

**D4 — The deterministic signal set.**
- `current_kernel`: the FULL, untruncated body of `Profile/me.md` (the agent needs the whole thing to edit); `None` when absent.
- `identity_backlinks`: `graph.backlinks(uri.build("profile","me"))`, each resolved to its source `Node` (kind, id, title) — framed as "entities projecting your identity." Capped at a sane max with a total count.
- `recent`: top-N `all_nodes()` by file mtime (reuse the memory-section ranking), as `RecentEntity`.
- `kind_counts`: nodes per kind (`KindCount`), the activity shape.
- `staleness`: kernel file mtime vs the newest node mtime → a small summary (e.g. kernel age + count of entities touched since the kernel was last edited).
- `guidance`: a fixed machine-readable string instructing the agent to draft prose enriching (not restating) the kernel, show the user, then call `entity.update(kind="profile", id="me", body=...)`, and to never silently mutate.
- *Out:* token/topic mining of "themes absent from kernel" — risky/noisy without NER; noted as a future signal.

**D5 — No-kernel degraded packet.**
When `Profile/me.md` is absent (or a stub), return a well-formed packet with `current_kernel=None`, `has_kernel=False`, the signals still populated (backlinks/recent/counts are meaningful even pre-kernel), and `guidance` that says "no kernel yet — offer to create one via `entity.create(kind='profile', id='me', ...)`." Never error.

## Risks / Trade-offs

- **[Agent must do the drafting — not turnkey] → Mitigation:** accepted per D1; the in-loop agent is an LLM and drafting from evidence is its job. Option B remains available if the user wants turnkey.
- **[Packet overlaps with intro's user/memory sections] → Mitigation:** intentional reuse; suggest is the edit-oriented, full-kernel (untruncated), backlink-heavy framing for the explicit "update my profile" affordance, distinct from intro's compact orientation. Shared assembler code, different framing.
- **[Staleness heuristic could nag] → Mitigation:** staleness is a reported signal, not an action; the verb only fires when the agent/user invokes it.
- **[Backlink resolution cost] → Mitigation:** one `backlinks` query + node lookups, capped — cheap and bounded, like the existing sections.

## Migration Plan

Purely additive: one new read verb + one assembler helper + one response model. No data/schema migration, no change to existing verbs. Rollback = remove the verb and helper.

## Open Questions

- Exact caps (max backlinks / recent shown) — finalize at implementation; reuse intro's `max_entities_per_section` default (5) as a starting point, but allow the full kernel through untruncated.
- Whether to surface a simple "frequent recent title tokens not in the kernel" hint — deferred (D4); revisit if the evidence-only packet proves too thin in practice.
