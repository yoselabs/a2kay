## Why

Every entity read through a verb (`entity.read`) emits one activity row via `@audited` (ADR 0011), but the MCP resource reads added by a2kay-mcp-resources / a2kay-entity-browse bypass that decorator entirely — so attaching an entity in claude.ai leaves no trace in the activity log. The log narrowed to read-side telemetry exactly so reads stay observable (ADR 0017); resource reads are a read surface with a blind spot. This closes it — the last deferred follow-on of the mcp-resources thread.

## What Changes

- The three entity resource handlers (`kay://entity`, `kay://entity/{kind}`, `kay://entity/{kind}/{id}`) emit one activity record per read, success or failure, reusing the existing `@audited` machinery (same redaction, latency, and result-label rules) — no new audit path.
- Resource reads are recorded under distinct verb names (`resource.entity.index` / `resource.entity.browse` / `resource.entity.read`) so the activity log distinguishes a resource attach from a verb call.
- A failed resource read (unknown kind, missing id) is recorded with its error label, not silently dropped.
- When no audit emitter is wired (CLI builds, unit tests), recording is a no-op — identical to how verbs behave without an emitter.

## Capabilities

### New Capabilities
<!-- None — extends the existing mcp-resources capability. -->

### Modified Capabilities
- `mcp-resources`: entity resource reads emit a read-side activity record (parity with `entity.read`), reusing the `@audited` emitter.

## Impact

- `src/a2kay/mcp_resources.py`: `register_entity_resources` gains an optional `audit: AuditEmitter | None` parameter; each handler is decorated with `@audited(verb, emitter=audit)`.
- `src/a2kay/app.py`: passes `c.emitter` into `register_entity_resources`.
- No change to the shared `entity_reader`, the audit store schema, write paths, or other surfaces. No new dependency.
