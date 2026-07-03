## Context

`a2kay-discovery` (archived 2026-05-29) shipped `MetaRouter.intro` and made it **self-orienting via its own tool description** — a deliberate hedge because the connect-time `server.instructions` nudge was deferred (ADR 0015 called it a `build_mcp_server(app, instructions=...)` workaround for an a2kit gap). That gap is now closed: a2kit ships a native, consumer-owned `McpConfig.instructions` field (`a2kit/config.py`), threaded into FastMCP's `instructions` and overridable via `A2KIT_MCP__INSTRUCTIONS` (env beats code, ADR 0022).

Current state: `app_from_components` constructs the `_Kay(a2kit.App)` subclass with **no `config` argument**, so `mcp.instructions` is `None` and the MCP server advertises no server-level guidance. An agent connecting to a2kay must already know to call `intro`; nothing tells it to.

Constraint from the existing spec: discovery MUST NOT depend on any client honoring `server.instructions` (it is advisory; many clients ignore it; a2kay serves a flat tool catalog so `intro`'s own description is always visible). This change therefore adds a **best-effort, additive** nudge — it must not weaken that guarantee.

## Goals / Non-Goals

**Goals:**
- Populate MCP `server.instructions` with a concise (~250 char) "call `intro` first" pitch so clients that surface it orient the agent at connect time.
- Honor a2kit's env-beats-code contract: `A2KIT_MCP__INSTRUCTIONS` wins; a2kay only fills the field when the loaded config left it unset.
- Keep the pitch deterministic and build-time (no file I/O, no LLM, no per-request work).
- Leave `intro`, `MetaRouter`, and `services/discovery.py` behavior untouched.

**Non-Goals:**
- Making any orientation *depend* on `server.instructions` (it stays advisory; the self-orienting tool description remains load-bearing).
- Sourcing the pitch from `.a2kay/prompt.md` (that file feeds the long-form `copilot` section of `intro`; coupling a short connect pitch to it conflates two needs — see Decisions).
- Per-vault / per-instance customization of the pitch beyond the env override (a future knob if ever needed).
- Wiring the `intro_regen` context-overlay job (separate change; tracked in backlog).

## Decisions

**D1 — Fixed module-level constant, not `.a2kay/prompt.md`.**
The pitch is a single `_INTRO_PITCH` string constant (~250 char): something like *"This is a personal knowledge base served over a2kit. Call the `intro` verb first to learn its ontology, ID/path conventions, available skills, and active context before reading or writing."*
- *Why not prompt.md:* `.a2kay/prompt.md` is the source of `intro`'s `copilot` section — the user's full, potentially long KB conventions. `server.instructions` wants a short, fixed orientation pitch. Reusing prompt.md would either bloat the instructions field (a user grows prompt.md into full conventions) or constrain prompt.md to stay pitch-sized. Keep them decoupled: prompt.md = copilot conventions (surfaced *inside* intro), constant = connect nudge.
- *Why a constant over computed:* determinism (same build → same instructions), zero file I/O at App-build, no failure mode if prompt.md is absent.
- Correct the now-misleading `_PROMPT_STUB` comment in `layout.py` (it says "server-instructions seed surfaced to agents on connect") to state it feeds the `intro` `copilot` section.

**D2 — Inject via `config=`, filling only when unset (env-beats-code).**
In `app_from_components`: build `cfg = A2kitConfig()` (its `BaseSettings` sources read `A2KIT_MCP__INSTRUCTIONS` from env), then `if cfg.mcp.instructions is None: cfg.mcp.instructions = _INTRO_PITCH`, then pass `config=cfg` into the `_Kay` App subclass (`a2kit.App.__init__` accepts `config`; `_Kay` does not override `__init__`).
- *Why fill-only-when-unset:* a power user's `A2KIT_MCP__INSTRUCTIONS` must win (ADR 0022). Constructing `A2kitConfig()` first lets env populate the field; a2kay only supplies a default when env was silent. This preserves the documented precedence without a2kay re-implementing the layering.
- *Alternative considered — pass `McpConfig(instructions=_INTRO_PITCH)` unconditionally:* rejected; an explicit init value would shadow the env override, breaking env-beats-code.

**D3 — Spec as a delta on `discovery-handshake`, additive requirement.**
Add one requirement (the connect-time pitch is populated, env-overridable, best-effort) without touching the existing "intro is self-orienting" / "discovery does not require server.instructions" requirements — they remain true and are explicitly complemented.

## Risks / Trade-offs

- **[Advisory field ignored by many MCP clients] → Mitigation:** by design this is additive; the self-orienting `intro` tool description (existing requirement) is the load-bearing path and is untouched. Worst case the pitch is silently dropped by a client — no regression.
- **[a2kay clobbers a user's env override] → Mitigation:** D2's fill-only-when-`None` guard, asserted by a test that sets `A2KIT_MCP__INSTRUCTIONS` and checks the built App keeps the env value.
- **[Passing `config=` perturbs other a2kit config defaults] → Mitigation:** `A2kitConfig()` with no args is exactly what `App.__init__` already constructs internally when `config=None`; we construct the same object and only touch `mcp.instructions`, so log/http/cli config are unchanged. A test asserts the App still builds and serves.
- **[Pitch drifts from what `intro` actually returns] → Mitigation:** keep the constant generic ("ontology, conventions, skills, context") rather than enumerating exact sections, so it stays correct as `intro` evolves.

## Migration Plan

Pure additive wiring; no data or schema migration. Deploy is a normal release. Rollback = revert the `app.py` change (the field returns to `None`, discovery still works via the tool description). No state to undo.

## Open Questions

- Exact wording/length of `_INTRO_PITCH` — finalize at implementation (target ~200-300 char, generic section naming). Not blocking.
