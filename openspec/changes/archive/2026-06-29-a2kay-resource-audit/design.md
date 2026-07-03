## Context

`@audited(verb, *, emitter=None)` (ADR 0011) wraps an async function: it times the call, redacts sensitive kwargs (drops `body`/`frontmatter`/`file`/`bytes`/`binary`), labels the result (`ok` / `warn:*` / `error:<kind>:<reason>`), and appends one `AuditEntry` on the way out. For router verbs it finds the `_AuditEmitter` on `self.audit`; it also accepts an explicit `emitter=` (the documented test hook). The resource handlers in `register_entity_resources` are plain closures with no `self`, but they *do* have the emitter in lexical scope once it is passed in — so the explicit-emitter path fits exactly. `inspect.signature` follows `__wrapped__`, so an `@audited`-wrapped handler still presents its `(kind)` / `(kind, id)` signature to FastMCP for template binding (the same stack verbs already use under `@a2kit.read()`).

## Goals / Non-Goals

**Goals:**
- One activity record per resource read, success or failure, for all three tiers.
- Reuse `@audited` verbatim — same redaction, latency, and result-label semantics as verbs; no second audit code path.
- Distinct verb names so a resource attach is distinguishable from a verb call in the log.
- No-op without an emitter (CLI / tests), exactly like verbs.

**Non-Goals:**
- Recording resource *list* enumeration counts or response sizes (the row records the call, not the payload — consistent with verbs).
- A new audit-store column or schema bump (the existing `AuditEntry` shape suffices).
- Auditing reads on any future non-entity resource (none exist yet).

## Decisions

**1. Reuse `@audited` with an explicit `emitter=`, do not hand-roll emission.**
Decorate each handler `@audited("resource.entity.<tier>", emitter=audit)` beneath `@app.mcp.resource(...)`. This inherits redaction (kind/id are safe and kept; nothing sensitive flows through these handlers anyway), latency timing, and the `ok`/`error:*` labeling for free. Alternative (each handler builds and appends its own `AuditEntry`) was rejected: it duplicates the timing/label/redaction logic and would drift from the verb path.

**2. Decorator order: `@app.mcp.resource` outside, `@audited` inside.**
`@audited` wraps the function first (innermost), and `@app.mcp.resource` records the wrapped callable. `functools.wraps` + `__wrapped__` keep the signature visible to FastMCP. This matches the verb stack (`@a2kit.read()` outside, `@audited` inside).

**3. Distinct verb names per tier.**
`resource.entity.index`, `resource.entity.browse`, `resource.entity.read`. The `resource.` prefix and per-tier leaf let the activity log separate "client attached an entity" from "agent called `entity.read`", which are different signals. Alternative (reuse `entity.read`) was rejected: it would conflate two surfaces.

**4. Record failures too.**
`@audited` emits in its `finally`, capturing `error:<kind>:<reason>` when the handler raises (unknown kind / missing id → `NotFoundError`). A failed attach is itself signal; dropping it would blind the log to bad resource requests.

**5. Optional emitter, no-op when absent.**
`register_entity_resources` gains `audit: AuditEmitter | None = None`. With `None`, `@audited` emits nothing (its emitter is None) — identical to a router built without `.audit`. CLI builds and unit tests stay silent.

## Risks / Trade-offs

- **[A burst of resource reads inflates the activity log]** → Same volume contract as verb reads; the log is already sized for read-side telemetry (ADR 0017). No new amplification — one row per read, as everywhere.
- **[`@audited` on a non-`self` function relies on the explicit-emitter path]** → That path is the decorator's documented test hook and is exercised by the existing audit tests; we add direct coverage that a resource read writes exactly one row.

## Migration Plan

Additive. One new optional parameter, three decorators, one call-site change. No store migration, no schema bump, no config. Rollback = drop the decorators and the parameter.

## Open Questions

- Should resource reads carry the requesting principal distinctly from verb calls? Deferred — the emitter already stamps instance/principal uniformly; no per-surface principal split exists yet.
