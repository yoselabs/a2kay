## Why

claude.ai (the surface for Morgan and any non-engineer instance) can call a2kay's tools but cannot pull an entity's content into context the way it attaches a file: an agent must call `entity.read` and the model copies the body forward by hand. MCP resources are the native, model-visible way to make `kay://` entities attachable. ADR 0015 reserved `kay://entity/...` resource exposure for "now that the audit confirms support" (`@app.mcp.resource`); a2kit 0.43 ships that surface, so this is unblocked and small.

## What Changes

- Register a parameterized MCP resource `kay://entity/{kind}/{id}` whose read returns the entity's canonical markdown (frontmatter + body) with `text/markdown` media type. Resolution reuses the existing entity path + frontmatter machinery (no new write path, no second backend).
- Register a static index resource `kay://entity` that lists the addressable entity kinds (with counts and the `kay://entity/{kind}/{id}` address shape) so a client can discover what is attachable without enumerating thousands of documents.
- A resource read for an unknown kind or id raises a clear resource error (surfaced by MCP as not-found), never a crash.
- Resources are MCP-only by construction (`@app.mcp.resource` is single-surface); CLI and HTTP surfaces are untouched.
- Read-only: no mutation, no new verb. Reuses `OntologyStore`, `GraphStore`, `core.file_pattern`, and `core.frontmatter_io`.

## Capabilities

### New Capabilities
- `mcp-resources`: a2kay entities are exposed as readable MCP resources (`kay://entity/{kind}/{id}` content + a `kay://entity` index), so MCP clients (claude.ai) can attach entity content to context directly.

### Modified Capabilities
<!-- None. Purely additive — no existing requirement changes. Intro does not need to advertise resources in v0.2 (clients enumerate the MCP resource list natively). -->

## Impact

- New registration helper wiring `@app.mcp.resource` handlers onto the App in `app_from_components` (`src/a2kay/app.py`), closing over the vault/ontology/graph components.
- A small shared entity-markdown reader (extracted so the resource and `entity.read` resolve content the same way).
- No new dependency (a2kit 0.43 already provides the resource surface; FastMCP under it).
- No change to write paths, the reconciler, jobs, or sync.
