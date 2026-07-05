## Why

The read/retrieval surface has three sharp edges the node-model sequence left open. (1) `download(format=link)` is `not_implemented`, so the only way to pull a 155 MB call recording is `format=bytes` — brutal, and no Claude client auto-fetches a bare link, so a link alone is a dead end. (2) Typed errors name the problem but not the fix: "unknown type" or "unknown filter field" tells the agent it was wrong without telling it the valid set, so it guesses again. (3) The next change (B2 `attachment-projection`) needs a place to surface projection status on read, and there is no seam for read-side augmentation — bolting it onto the read verb ad hoc would be the third hardcoded subscriber after `_search_update`. Doing these three together hardens the surface the agent actually reads through, and lays the enricher seam B2 depends on.

## What Changes

- **F1 — retrieval safety.** `download(format=link)` stops returning `not_implemented`; it returns a **resource_link** (a URI + name/media-type, no bytes). Add one additive MCP tool, **`fetch_resource(uri)`**, that resolves a resource_link to its content, since no Claude client auto-fetches links. Set `_meta[anthropic/maxResultSizeChars]` on read/search results so KB **text** stays inline. Enforce a **1 MB binary ceiling** on `format=bytes` — over it, the verb refuses and points at `format=link` + `fetch_resource`.
- **F4 — self-correcting errors.** Every typed error raised on a wrong-input path carries its **valid set** in `details`: unknown type → the registered types; unknown filter field → the allowed fields; not-found on a node → nothing invented, but a stable shape. The agent reads the valid set and corrects without a second round-trip. **No `describe` on MCP** — `intro` prescribes *when*, the CLI `describe` carries fields, and these errors self-correct; that division stays.
- **D — read-enricher seam.** A read response gains a stable **`meta` envelope** populated by a **first-party, read-only enricher pipeline**, keyed by frontmatter field. Enrichers are package code only (no vault-supplied plugins — that would be RCE) and may not mutate (no side effects). The **first enricher surfaces projection status** via live lookup, which is exactly the seam B2 attaches to.
- **BREAKING (wire-additive only):** the frozen MCP surface goes from **eleven → twelve** tools (`fetch_resource` added). No tool removed or renamed. The `meta` envelope is additive on read responses.

## Capabilities

### New Capabilities
- `read-enrichers`: a first-party, read-only, field-keyed enricher pipeline that populates a stable `meta` envelope on read responses; projection-status live-lookup is the first enricher.
- `self-correcting-errors`: uniform typed errors that carry the valid set (registered types, allowed fields) in `details` so an agent can correct from the error alone.
- `resource-retrieval`: the `fetch_resource(uri)` tool, resource_link results, `_meta[maxResultSizeChars]` inline-text hint, and the 1 MB binary ceiling.

### Modified Capabilities
- `entity-attachments`: `download(format=link)` returns a resource_link instead of `not_implemented`; `format=bytes` gains the 1 MB ceiling.
- `mcp-surface`: the frozen agent-tool set gains `fetch_resource` (eleven → twelve); the invariant test is updated.

## Impact

- Code: `routers/entity.py` (`download`, `read`), `routers/responses.py` (resource_link model, `meta` envelope, error-detail shapes), `core/typed_errors.py` (valid-set details), new `services/enrichers/` (pipeline + projection-status enricher), new `fetch_resource` verb (`routers/entity.py` or a small retrieval router), `mcp_resources.py` / a2kit `_meta` wiring.
- Tests: `tests/routers/test_mcp_surface.py` + `tests/test_mcp_surface_invariant.py` (frozen set → twelve), new enricher + error + retrieval tests.
- No new dependency. MCP surface additive-only. Sets up B2 `attachment-projection` (consumes the enricher seam + resource_link).
