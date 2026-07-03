## Why

Every conversation against a2kay currently starts blind. A fresh agent on
claude.ai (or the CLI) has to re-derive the ontology, guess ID conventions, and
ask where files live before it can do useful work. R140 found the dominant 2026
pattern is a small self-describing manifest at boot plus progressive disclosure
on demand (Anthropic Skills three-tier, Tencent IMA 4-module memory, MCP-Zero,
A2A Cards). The foundation provides CRUD + graph + ontology; discovery is the
thin layer that lets an agent orient from turn zero at a bounded token cost.

## What Changes

- Add a top-level **`MetaRouter`** (slug `meta`, the 5th of the ≤6 router cap
  from spike S5) exposing one verb in v0.1:
  `intro(sections, detail, max_entities_per_section)`.
- `intro` returns an **IMA-style multi-module manifest** assembled from existing
  sources, with **progressive disclosure**: L0 ~400 tokens (default), L1 ~1.5K
  (`detail=True`), L2+ via follow-up CRUD/graph calls.
- Section taxonomy: `copilot` (`.a2kay/prompt.md`), `user` (`Profile/me.md` +
  `me.distilled.md`), `memory` (recently-touched / active focus), `skills`
  (`.a2kay/skills/` index), `ontology` (registered kinds + file_patterns, one
  line each), `where_to_look` (derived from file_patterns), `stats` (node counts
  per kind, broken_refs total).
- Give `intro` a **self-orienting tool description** ("call this first to learn
  the ontology, conventions, and where things live") so a cold agent discovers
  it from the flat tool catalog — the reliable, client-independent nudge.
- `intro` **degrades gracefully** to hand-authored content when `*.distilled.md`
  overlays are stubs (profile/context regen is deferred to a later change).
- The `meta` verb is exposed on MCP, API, and CLI (`a2kay meta intro`).
- **DEFERRED (not in this change):** wiring the advisory MCP `server.instructions`
  connect-time pitch. It is optional in the MCP spec (clients MAY inject it),
  claude.ai's honoring of it is unconfirmed, and a2kit exposes no path for it
  without an a2kay serve fork. Discovery here does not depend on it; assumes
  serving with `code_mode=False` (flat catalog).

This change composes foundation capabilities; it adds no new heavy dependencies
and mutates no existing data.

## Capabilities

### New Capabilities
- `discovery-handshake`: the `MetaRouter.intro` verb, its section taxonomy and
  source-mapping, progressive-disclosure token tiers, graceful degradation when
  overlays are stubs, and the MCP `server.instructions` seed that points cold
  agents at `intro`.

### Modified Capabilities
<!-- None. Discovery reads existing sources (prompt.md, profile, graph, skills
     index) and adds no requirements to baselined capabilities. The server entry
     point gains instruction wiring, but no foundation spec's behavior changes. -->

## Impact

- **New code**: `src/a2kay/routers/meta.py` (MetaRouter + intro), section
  assemblers (likely `src/a2kay/services/discovery.py`), response models in
  `routers/responses.py`.
- **Modified code**: `src/a2kay/app.py` (register MetaRouter). Possibly
  `core/layout.py` if a `context.distilled.md` path property is needed for the
  `memory` section. No serve-path or entry-point change (instructions deferred).
- **Dependencies**: none new.
- **Surfaces**: MCP/API/CLI all gain `intro`; CLI gains `a2kay meta intro`. A
  cold agent discovers `intro` from the flat catalog by its description.
- **Token budget**: L0 default must stay ≈400 tokens — assembly must truncate
  per `max_entities_per_section` and summarize, not dump.
