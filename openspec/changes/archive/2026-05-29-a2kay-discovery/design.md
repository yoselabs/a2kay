## Context

Foundation (archived `2026-05-29-a2kay-foundation`) provides 4 routers
(ontology, entity, graph, admin), the GraphStore, OntologyStore, and the
portable `.a2kay/` layout. ADR 0015 (Accepted) locks the discovery design:
a 5th top-level `MetaRouter` with an `intro` verb returning an IMA-style
manifest under progressive-disclosure token tiers. R140 is the research basis;
the a2kit audit confirmed MCP resources are supported and that
`build_mcp_server(app, instructions=...)` can set `server.instructions` even
though `App` exposes no direct setter.

The sources `intro` reads already exist or are scaffolded by the foundation:
`.a2kay/prompt.md` (written by `VaultLayout.scaffold_config`), `Profile/me.md`
(profile kernel), the OntologyStore schemas, and the GraphStore (node counts,
broken_refs, recently-touched). The distilled overlays (`me.distilled.md`,
`context.distilled.md`) are deferred-regen stubs per ADR 0016 — discovery must
read them when real and fall back when stubs.

## Goals / Non-Goals

**Goals:**
- One cheap call orients a cold agent: ontology shape, ID conventions, where
  files live, who the user is, what is active, what skills exist.
- L0 ≈400 tokens by default; L1 ≈1.5K via `detail=True`; deeper via follow-up
  CRUD/graph calls.
- MCP clients (claude.ai) see a connect-time pitch that names `intro`.
- Zero new persisted state; zero new heavy dependencies; no mutation.

**Non-Goals:**
- Profile/context distillation (regen jobs) — a later change; here we only read.
- MCP resources (`kay://entity/...`) — reserved for v0.2 (audit-confirmed, not
  built now).
- A `search`/`recall` verb — that is `a2kay-search`, blocked on `qmd embed`.
- A second meta verb — v0.1 ships only `intro`.

## Decisions

- **5th router, slug `meta`.** Mirror the existing router shape
  (`a2kit.Router`, `@a2kit.read`, `@audited("meta.intro")`, `tools = (intro,)`,
  Pydantic return). Wire it in `app.py` after the foundation four, asserting the
  ≤6 cap holds. Alternative considered: fold `intro` into AdminRouter — rejected
  because admin is CLI-only (`expose=("cli",)`) and `intro` must reach MCP/API.

- **Assembly lives in a service, not the router.** `services/discovery.py`
  owns section assemblers (one function per section) taking the already-DI'd
  stores; the router just orchestrates which sections to build and applies the
  tier budget. Keeps the router thin (A2K014 SLOC budget) and the assemblers
  unit-testable without the App. Alternative: assemble inline in the verb —
  rejected on testability + SLOC.

- **Typed result via section sub-models.** `IntroResult` in `responses.py` with
  optional fields per section (`copilot: CopilotSection | None`, `ontology:
  list[KindLine]`, `stats: StatsSection`, ...). Optional fields let the section
  filter and graceful-degradation return `None` cleanly and satisfy A2K011
  (no loose dict return). The one unavoidable free-form area (frontmatter-ish
  profile metadata) reuses the foundation's A2K-NO-DICT-disabled pattern only if
  needed; prefer flattening to typed fields.

- **Token tiers by truncation, not by a tokenizer.** L0 truncates each section's
  entity list to `max_entities_per_section` and head-truncates prose
  (`copilot`/`user`) to a fixed char budget that empirically lands near 400
  tokens; L1 lifts the prose truncation and raises list caps. We approximate
  tokens by characters (≈4 chars/token) rather than importing a tokenizer —
  cheaper, deterministic, good enough for a budget target. A test asserts the L0
  serialized size stays under a char ceiling.

- **`ontology` one-liner is derived.** `KindSchema` has no kind-level
  description field. The one-line summary is composed from `name` +
  `file_pattern` + required-relation count (e.g. `project — Projects/{id}/…,
  2 required rels`). If a richer summary is wanted later, add an optional
  `summary: str | None` to `KindSchema` — out of scope here.

- **`memory` = recently-touched from the graph.** Use node mtime / index order
  from GraphStore to surface the N most-recently-touched entities. No new store.
  `context.distilled.md` is read if present (add a `context_distilled_path`
  property to `VaultLayout`); otherwise the section is graph-only.

- **`intro`'s own tool description is the reliable nudge — `server.instructions`
  is deferred.** The discovery design originally leaned on MCP
  `server.instructions` to tell a cold agent "call `intro` first." Two findings
  changed that: (1) `instructions` is advisory in the MCP spec (clients MAY
  inject it) and claude.ai's honoring of it is unconfirmed; (2) verified against
  editable `../a2kit`, there is no app-level or config path for it — `McpConfig`
  has no such field and the bundled `a2kit.run` → `serve` never threads
  `instructions=`, so wiring it would require an a2kay-owned serve fork.
  **Decision (this change):** assume a2kay serves with **`code_mode=False`** (flat
  catalog) so `intro` is listed by name like every other verb, and make the
  verb's *own* tool description self-orienting (a concise "call this first to
  learn the KB's ontology, conventions, and where things live"). That is the
  always-visible, client-independent channel. The connect-time
  `server.instructions` nudge and its serve-fork/a2kit-ask are explicitly
  **deferred** (see Open Questions) — they are an enhancement, not load-bearing,
  and discovery must not depend on them. The serving posture itself (code-mode
  on/off, transport) is an ops decision settled at deploy, out of scope here.

## Risks / Trade-offs

- **[Char-based token budget drifts from real tokenizer]** → target a
  conservative char ceiling (~1600 chars ≈ 400 tok) and test the serialized L0
  size; acceptable for a discovery manifest whose job is orientation, not
  precision.
- **[`build_mcp_server(app, instructions=...)` is the audit-named workaround; a2kit may later add a setter]** → isolate the call in one place in the MCP entry point so a future `App.instructions` setter is a one-line swap.
- **[`memory` recency depends on index freshness]** → first-light indexing runs
  at build; recency is "as of last index/reconcile", documented in the section.
- **[Section assembly reads the live vault on every call]** → `intro` is read
  and cheap (small files + graph queries already in memory); no caching in v0.1,
  revisit if profiling shows cost.

## Open Questions

- **`server.instructions` connect-time nudge (DEFERRED — address later, per
  Robin):** whether to ship it at all depends on a cheap empirical check — does
  claude.ai (the primary remote target) actually inject MCP server instructions?
  If yes, the clean enablement is an **a2kit ask**: add `instructions: str | None`
  to `McpConfig` and have `build_mcp_server` fall back to
  `runtime.config.mcp.instructions` when the kwarg is absent (mirrors the
  `structured_output` precedent), so a2kay sets it via
  `App(config=A2kitConfig(mcp=McpConfig(instructions=...)))` with no serve fork.
  Until verified, this change does NOT wire it; `intro`'s tool description
  carries the orientation nudge instead.
- **Serving posture:** this change assumes `code_mode=False` for discoverability.
  If a2kay later serves with code-mode on (token savings on a large verb
  surface), revisit how `intro` surfaces (ranking in code-mode `search` + the
  deferred `server.instructions` nudge). Ops decision, tracked separately.
- Should `where_to_look` collapse with `ontology` (file_pattern already shown
  there)? Leaning keep-separate so an agent can request just the "where" cheaply;
  revisit if the two sections feel redundant in practice.
