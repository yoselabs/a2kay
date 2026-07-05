## 1. F4 — self-correcting errors (do first; smallest, unblocks nothing but lowest risk)

- [x] 1.1 Write tests: unknown type raises `UnknownTypeError` with `details.reason=="unknown_type"` and `details.registered` = sorted registered types; entity-not-found still raises `NotFoundError`; unknown download format carries `details.allowed==["bytes","link"]`. (tests-first)
- [x] 1.2 Add a shared `require_type(schemas, type_)` helper (raises `UnknownTypeError` with the registered-set details) and converge the five "type not registered" sites onto it: `services/ontology_store.py:76,125`, `services/entity_reader.py:31`, `routers/_entity_helpers.py:56`, `mcp_resources.py:76`.
- [x] 1.3 Add `details.allowed=["bytes","link"]` to `download`'s `invalid_format` raise (`routers/entity.py:541`).
- [x] 1.4 Catch-site audit: grep every `except NotFoundError` / caller of the converged sites; confirm none relied on the type-vs-entity distinction being both `NotFoundError` (`profile_regen` read+catch is entity-not-found — unaffected). Updated the tests that asserted `NotFoundError` for the *type*-not-registered path to expect `UnknownTypeError`.
- [x] 1.5 `make check` green.

## 2. F1 — wire ceiling, resource_link, fetch_resource

- [x] 2.1 Write tests: `download(format=bytes)` over 1 MiB refuses with `attachment_too_large_for_wire` (details carry size/limit/uri/hint); `download(format=link)` returns a `resource_link` (uri `kay://attachment/{type}/{id}/{name}`, name, media_type, size, no bytes); `fetch_resource(uri)` returns bytes for an in-bounds attachment, refuses over-ceiling, and refuses a vault-escaping uri with `attachment_out_of_bounds`. (tests-first)
- [x] 2.2 Add `ResourceLink` model to `routers/responses.py` (`uri, name, media_type, size`); add `link: ResourceLink | None = None` to `DownloadResult`; retire the `not_implemented` stub field usage.
- [x] 2.3 Add `AttachmentTooLargeError` (`kind="policy"`) to `core/typed_errors.py`; add a named `WIRE_BYTES_LIMIT = 1 MiB` next to `_MAX_ATTACHMENT_BYTES` in `core/attachments.py`.
- [x] 2.4 Add a shared `_bytes_or_refuse` choke point in the attachment helpers (size from stored `attachments[].size` else `stat()`), used by both `download(format=bytes)` and `fetch_resource`.
- [x] 2.5 Rewrite `download`: `format=link` builds the `kay://attachment/...` uri + `ResourceLink`; `format=bytes` routes through `_bytes_or_refuse`.
- [x] 2.6 Add `fetch_resource(*, uri)` read verb on EntityRouter: parse `kay://attachment/{type}/{id}/{name}`, reuse `_select_attachment` + `att.resolve_within(vault)` + `_bytes_or_refuse`; add to `EntityRouter.tools`.
- [x] 2.7 Document the `kay://attachment/{type}/{id}/{name}` scheme in `docs/glossary.md` alongside `kay://entity/...`.
- [x] 2.8 `make check` green.

## 3. F1 — freeze the surface at twelve

- [x] 3.1 Add `fetch_resource`/`entity_fetch_resource` to `_FROZEN_MCP_TOOLS` + `_FROZEN_LEAVES` (`tests/test_mcp_surface_invariant.py`) and `_EXPECTED_MCP` (`tests/routers/test_mcp_surface.py`); update the "eleven"→"twelve" wording/assertions.
- [x] 3.2 Run both invariant tests; confirm the set is exactly twelve.

## 4. D — read-enricher seam + first enricher

- [x] 4.1 Write tests: an enricher declaring field `attachments` runs only when the field is present; reading an entity with 2 attachments yields `meta["attachments"]` (count 2, has_raw true); an entity with none yields `meta == {}`; the pipeline hands no writer to enrichers (purity by construction). (tests-first)
- [x] 4.2 Add `services/enrichers/` package: `Enricher` protocol (`fields: tuple[str,...]`, `enrich(ctx) -> dict`), `EnrichContext` (read-only doc + graph views), and `run_enrichers(ctx, enrichers) -> dict` (runs only field-intersecting enrichers, shallow-merges under `meta`, pure).
- [x] 4.3 Add the `attachments` enricher (keyed on `attachments`, emits `{count, has_raw, names}`); register it in package code at app build.
- [x] 4.4 Add `meta: dict[str, Any] = {}` to `EntityRead`; wire `run_enrichers` into `entity.read` after doc/graph are in hand (no extra reads).
- [x] 4.5 `make check` green.

## 5. Verification & close

- [x] 5.1 `openspec validate --strict surface-hardening` (delta specs present) and full `make check` green whole-tree, no carve-outs.
- [x] 5.2 Real-vault read-only smoke: index `~/Documents/Knowledge` read-only, read a known entity, confirm `meta` envelope present and node/edge counts unchanged. (Verified: 351 nodes, read `project/114`, `meta` present, graph unmutated. Also fixed a pre-existing `type_`→`type` DB-column bug in the index smoke, never caught because it's opt-in.)
- [x] 5.3 Log the a2kit follow-up (MCP-result `_meta[anthropic/maxResultSizeChars]` emit hook) in `docs/backlog.md`.
- [ ] 5.4 Update project memory with the outcome. (Left to the caller — implementation-only per handoff.)
