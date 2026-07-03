## 1. Shared entity reader

- [x] 1.1 Write a failing test that the shared reader resolves an entity's canonical markdown (frontmatter + body) from a real temp vault, and raises a typed not-found for a missing id and an unknown kind.
- [x] 1.2 Extract the read core into a shared reader (`resolve path via core.file_pattern → frontmatter_io.read → serialize to markdown`), reusing the existing path-resolution helper; have `EntityRouter.read` call it so the verb and the future resource share one path.
- [x] 1.3 Confirm `make check` stays green and `EntityRouter.read` behavior is unchanged (existing entity tests still pass).

## 2. Entity resource handlers

- [x] 2.1 Write a failing test (real temp vault + built App) that reading `kay://entity/{kind}/{id}` returns the entity's markdown as `text/markdown`, and that the same kind/id via `entity.read` resolves the same content.
- [x] 2.2 Write a failing test that an unknown kind and a missing id each raise a typed error surfaced as a resource read failure (server does not crash).
- [x] 2.3 Implement `register_entity_resources(app, *, vault, ontology, graph)`: a `@app.mcp.resource(uri="kay://entity/{kind}/{id}")` handler closing over the shared reader, returning markdown with `text/markdown`; not-found → typed error.

## 3. Entity index resource

- [x] 3.1 Write a failing test that reading the static `kay://entity` resource returns a markdown listing of kinds with counts and the `kay://entity/{kind}/{id}` address shape, and does NOT enumerate individual documents.
- [x] 3.2 Implement the `@app.mcp.resource(uri="kay://entity")` index handler: list ontology kinds with per-kind counts (ontology + graph), plus the address shape.

## 4. Wiring + surface guarantees

- [x] 4.1 Call `register_entity_resources(...)` from `app_from_components` after the App is constructed, closing over the built vault/ontology/graph components.
- [x] 4.2 Write a test asserting both resources are registered on the MCP surface, the existing tool set is unchanged, and no resource is reachable from CLI/HTTP (MCP-only by construction).
- [x] 4.3 Run the full `make check` (ruff + format + ty + a2lint + pytest) green with no carve-outs; verbs/handlers async via `asyncio.run` in tests (not pytest-asyncio).
