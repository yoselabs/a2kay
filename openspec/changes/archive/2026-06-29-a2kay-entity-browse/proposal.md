## Why

a2kay-mcp-resources shipped two resource tiers — `kay://entity` (which kinds exist) and `kay://entity/{kind}/{id}` (read one entity) — but nothing between them. A client that learns a kind exists has no way to discover the ids within it short of already knowing them; the discovery path has a gap. The middle tier `kay://entity/{kind}` closes it, completing a clean three-tier browse: kinds → ids-in-a-kind → entity content.

## What Changes

- Register a templated MCP resource `kay://entity/{kind}` returning a compact markdown listing of the entities of that kind — each row carrying its `id`, `title` (when set), and `kay://entity/{kind}/{id}` URI. The listing reads from `graph.all_nodes()` filtered by kind (no file reads; the graph already holds id/title/uri).
- A read for a kind absent from the ontology raises a typed not-found error (consistent with the entity-content resource); a registered kind with no entities returns an empty listing (header only), not an error.
- The handler joins the existing `register_entity_resources(...)` registration alongside the index and content resources. MCP-only, read-only, additive — no new module, no new write path.

## Capabilities

### New Capabilities
<!-- None — this extends the existing mcp-resources capability. -->

### Modified Capabilities
- `mcp-resources`: add the middle browse tier `kay://entity/{kind}` (list entities within a kind) so the resource discovery path is complete (kinds index → list-by-kind → entity content).

## Impact

- `src/a2kay/mcp_resources.py`: one additional `@app.mcp.resource` handler in `register_entity_resources` plus a small render helper. No signature change (already closes over `ontology` + `graph`).
- No change to the shared `entity_reader`, write paths, jobs, sync, or other surfaces. CLI/HTTP untouched (MCP-only by construction).
- No new dependency.
