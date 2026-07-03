## 1. Browse resource

- [x] 1.1 Write a failing test (real temp vault + built App) that reading `kay://entity/{kind}` for a kind with several entities returns a markdown listing with one row per entity carrying id, title (when set), and the `kay://entity/{kind}/{id}` address — and that it does NOT include entities of other kinds.
- [x] 1.2 Write a failing test that a registered kind with no entities returns an empty listing (header only, no rows) and does not raise, while an unknown kind raises a typed `NotFoundError`.
- [x] 1.3 Implement the `@app.mcp.resource(uri="kay://entity/{kind}")` handler inside `register_entity_resources`: unknown kind (not in `ontology.schemas`) → `NotFoundError`; else list `graph.all_nodes()` filtered by kind, sorted by id, rendered as a markdown table (`text/markdown`).

## 2. Compose + verify

- [x] 2.1 Write a test asserting all three resource tiers (`kay://entity`, `kay://entity/{kind}`, `kay://entity/{kind}/{id}`) are registered on the MCP surface and the browse tier is additive (does not shadow the others, not projected as a tool).
- [x] 2.2 Run the full `make check` (ruff + format + ty + a2lint + pytest) green with no carve-outs; handlers async via `asyncio.run` in tests (not pytest-asyncio).
