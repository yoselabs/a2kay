## Why

ADR 0016's identity model has three layers: the declared kernel (`Profile/me.md`, human-owned), the distilled overlay (`me.distilled.md`, machine-owned), and a live layer. profile-regen + intro shipped the overlay/auto side. The one named-but-unbuilt piece is the **promotion path**: ADR 0016 specifies "a Phase 2 `profile.suggest()` verb [that] proposes kernel edits from observed activity; the user approves via normal `entity.update`." This change builds it, closing the identity story symmetrically (overlay = emergent/auto; kernel = declared/human-gated) and never silently mutating the kernel. It is self-contained — it reuses entity read + graph signals and is blocked on nothing external.

## What Changes

- Add a read-only, agent-facing `suggest_profile` verb that returns a structured **proposal packet** for updating the profile kernel: the current full kernel body, the identity signals an agent needs to draft an edit (backlinks framed as identity projection, recently-touched entities/kinds, kind counts, kernel-vs-activity staleness), and machine-readable `guidance` telling the agent to draft prose, show the user, and apply via `entity.update`.
- The verb is **strictly non-mutating** — pure read/assembly. The calling agent (already an LLM) drafts the prose; the user approves; `entity.update(kind="profile", id="me", body=...)` applies it. suggest assembles, the agent drafts, the user approves, entity.update applies.
- **Deterministic assembly, no LLM call in the verb** (Option A): same vault state in → same packet out, consistent with `intro`. Drafting prose inside the verb via `claude -p` (Option B) is deferred — it would put a slow subprocess in the request path and recurse claude-into-claude; recorded in design as a future "turnkey" enhancement.
- The verb lives on `MetaRouter` (the agent-facing identity/discovery surface that already assembles the `user` section from the same kernel + backlink signals). No new router — we are at the ≤6 cap.
- Degrades cleanly when no kernel exists yet (returns a packet that says "no kernel; offer to create one"), mirroring profile-regen's no-kernel no-op.

## Capabilities

### New Capabilities
- `profile-suggest`: a non-mutating, deterministic verb that assembles a profile-kernel-edit proposal packet (current kernel + identity signals + guidance) for an agent to draft from and apply via `entity.update`; never mutates the kernel.

### Modified Capabilities
<!-- none — this is a new read verb that changes no existing requirement -->

## Impact

- `src/a2kay/routers/meta.py` — new `suggest_profile` read verb; added to the `tools` tuple. (MetaRouter already has `layout`, `graph`, `ontology`.)
- `src/a2kay/services/discovery.py` — a new `profile_suggestion(...)` assembler helper alongside `user_section`/`memory_section`, reusing `frontmatter_io`, `_is_stub`, the mtime ranking, and `uri.build` for the profile backlink lookup.
- `src/a2kay/routers/responses.py` — new typed `ProfileSuggestResult` (+ small signal sub-models, reusing `RecentEntity`/`KindCount` where they fit).
- No change to profile-regen, the overlay, or `entity.update` (the application path is unchanged). Depends only on already-shipped pieces; no new third-party deps.
