## Context

Change 3 of the OKF/lean sequence. The read/retrieval surface has three gaps (proposal F1/F4/D). Grounding facts from the current tree:

- **download** (`routers/entity.py:518-549`) returns bytes for `format="bytes"`; `format="link"` returns a `DownloadResult(not_implemented=True)` stub (`entity.py:538-539`). No size ceiling — a 155 MB wav would base64 across the wire.
- **errors** — only `unknown_filter_field` carries a valid set today (`graph_store.py:278-281`, `details["allowed"]`). The five "type not registered" sites all raise a bare `NotFoundError(f"type not registered: {type_}")` with no registered-set and a duplicated message (`ontology_store.py:76,125`, `entity_reader.py:31`, `_entity_helpers.py:56`, `mcp_resources.py:76`). `UnknownTypeError` is declared (`typed_errors.py:69`) but **never raised** — dead.
- **read** returns `EntityRead` (`responses.py:75-84`); no `meta` field. No enricher seam anywhere (`enrich`/`projection_status`/`projection` all greenfield).
- **Substrate constraint (confirmed in a2kit 0.49.2 source):** a2kit exposes **no hook** for a verb to attach an MCP-result `_meta` (`anthropic/maxResultSizeChars`) or emit a protocol `ResourceLink`. Its `_meta` is an unrelated internal descriptor concept. So resource-link and the size-hint must be modeled **inside a2kay's own response models**, not via MCP protocol types.
- **attachments** frontmatter item shape is `{name, media_type, size, role}` (`_entity_attachments.py:134`); addressing key is `(type, id, name)`, the same key `download` already uses — there is no per-attachment URI yet.
- **Frozen MCP surface = ELEVEN**, pinned by two tests with `==` equality (`tests/test_mcp_surface_invariant.py:21-49`, `tests/routers/test_mcp_surface.py:21-37`).

## Goals / Non-Goals

**Goals:**
- `download(format=link)` returns a durable **resource_link** (uri + name/media-type/size, no bytes); `format=bytes` and the link-resolver enforce a **1 MB wire ceiling**.
- One additive MCP tool **`fetch_resource(uri)`** resolves a resource_link to bytes (under the ceiling), since no Claude client auto-fetches a link.
- Every wrong-input typed error carries its **valid set** in `details` (registered types; allowed fields; allowed formats), converging the five duplicated "type not registered" sites through one helper.
- A stable **`meta` envelope** on `read`, populated by a **first-party, read-only, field-keyed enricher pipeline** — the seam B2 `attachment-projection` attaches to.
- `make check` green whole-tree, no carve-outs; behavioral parts tests-first; MCP surface additive-only (eleven → **twelve**).

**Non-Goals:**
- **Served retrieval of >1 MB binaries** (the 155 MB wav path). resource_link is a *durable handle*; actually streaming it out-of-band (served-token-URL, then internet-public) is the deferred `format=link` served change (backlog). Over-ceiling `fetch_resource` refuses with a pointer, it does not stream.
- **The `_meta[anthropic/maxResultSizeChars]` client hint.** a2kit has no emit hook; achieving it needs an a2kit substrate change → logged as an a2kit follow-up (backlog). Safety (ceiling + link) is fully met without it; the hint is a display nicety, not a safety control.
- **Projecting attachment bodies** (docling/transcription) — that is B2. This change only lays the enricher seam and ships one real enricher.
- Enriching `search`/`query` hits. `meta` lands on `read` (EntityRead) only.

## Decisions

### D1 — resource_link is an a2kay response model, not the MCP `ResourceLink` type
a2kit can't surface a protocol `ResourceLink`, so add a plain `ResourceLink` **pydantic model** in `responses.py`: `{uri, name, media_type, size}`. `download(format=link)` populates `DownloadResult.link` with it (and no bytes). The uri scheme is new: **`kay://attachment/{type}/{id}/{name}`** — parallel to the existing `kay://entity/{type}/{id}` resource template, built on the same `(type, id, name)` key download already resolves. *Alternative rejected:* emit a real MCP `ResourceLink` — needs an a2kit change, violates "build on a2kit as-is"; and no Claude client auto-fetches links anyway, so the explicit `fetch_resource` tool is required regardless.

### D2 — `fetch_resource(uri)` is an additive read verb on EntityRouter
`@a2kit.read()` `fetch_resource(*, uri: str) -> DownloadResult`. Parses `kay://attachment/{type}/{id}/{name}`, runs the **same** `_select_attachment` + `att.resolve_within(vault)` boundary check + ceiling as `download`, returns bytes. Reuses download's machinery (one code path, one boundary check). Canonical name `entity_fetch_resource`, leaf `fetch_resource`, MCP-listed. *Alternative rejected:* a separate retrieval router — over-structure for one verb sharing EntityRouter's vault/graph/attachment helpers.

### D3 — the 1 MB wire ceiling is enforced at the single byte-emitting choke point
A shared `_bytes_or_refuse(bin_path, ...)` in the attachment helpers: if `size > 1 MiB` raise a typed error (`AttachmentTooLargeError`, `kind=policy`) whose `details` carry `{reason:"attachment_too_large_for_wire", size, limit, uri, hint:"format=link + served retrieval (deferred)"}`. Both `download(format=bytes)` and `fetch_resource` route bytes through it → a binary over 1 MB **never** crosses the MCP wire; its resource_link is the durable handle a future served-retrieval change resolves. The `size` for the ceiling comes from the stored `attachments[].size` when present, else `stat()`. *Why 1 MiB:* client-matrix research binary ceiling; large media must go by link.

### D4 — self-correcting errors: one helper, valid-set in `details`, glossary-aligned class
Add `require_type(schemas, type_)` (likely in `core/` or `services/ontology_store`) that raises **`UnknownTypeError`** (giving the dead-but-canonical glossary class its purpose) with `details={"reason":"unknown_type","type":type_,"registered":sorted(schemas)}`. Converge the five "type not registered" sites onto it. **Entity-not-found stays `NotFoundError`** (unchanged) — only *type*-not-registered moves to `UnknownTypeError`; both are `kind="input"` so MCP/CLI exit codes are unchanged. Also give `download`'s `invalid_format` its valid set (`details["allowed"]=["bytes","link"]`). *Catch-site audit (task):* confirm no caller distinguishes `NotFoundError` for the type-vs-entity cases (e.g. profile_regen's `read`+catch-`NotFoundError` is entity-not-found, unaffected). *Alternative rejected:* keep `NotFoundError` + add details only — leaves the glossary's canonical `UnknownTypeError` dead and contradicts the "one concept, one name" rule the sequence exists to enforce.

### D5 — read-enricher seam: first-party, read-only, field-keyed
New `services/enrichers/`: an `Enricher` protocol `fields: tuple[str,...]` + `enrich(ctx: EnrichContext) -> dict[str, Any]`, and a `run_enrichers(ctx, enrichers) -> dict` that runs only enrichers whose declared `fields` intersect the entity's frontmatter keys, shallow-merges their dict outputs under an outer `meta` envelope, and is **pure** (no writes, no I/O beyond the already-read doc/graph). Enrichers are **package code only** (registered at app build, never vault-supplied — vault plugins = RCE). `EntityRead` gains `meta: dict[str, Any] = {}`. Wired in `read` after the doc/graph are already in hand (no extra reads).

### D6 — the first shipped enricher is `attachments` (projection-status is the B2 addition)
The seam needs a real, testable consumer today, but `projection_status` doesn't exist until B2. So ship an **attachments enricher** (keys on the `attachments` field; emits `meta["attachments"]={"count":N,"has_raw":bool,"names":[...]}`) — genuinely useful now and it exercises field-keying (only entities with attachments get enriched). Design records that **B2 registers the projection-status enricher as the second registration** on the same protocol, keyed on the projection marker — that is the seam this change exists to prove. *Deviation from the scoping note* (which named projection-status as "the first enricher"): nothing is projectable yet, so attachments is the honest first consumer; the seam contract is identical either way.

### D7 — surface freeze goes to twelve, additive-only
Add `fetch_resource`/`entity_fetch_resource` to `_FROZEN_MCP_TOOLS` + `_FROZEN_LEAVES` (`test_mcp_surface_invariant.py`) and `_EXPECTED_MCP` (`test_mcp_surface.py`). No removals/renames. The tests keep their `==` exactness (the freeze stays a freeze, just at twelve).

## Risks / Trade-offs

- **Over-ceiling binaries are unreachable over MCP until served retrieval ships.** → Accepted and intended: bytes-over-MCP for 155 MB is the anti-pattern being closed. The resource_link is durable, so the deferred served-retrieval change makes them fetchable without any wire change here.
- **`_meta` size hint deferred → very large *text* bodies may be client-truncated.** → Low: `read` returns body as a normal string; truncation is display-only, not data loss, and the file is always re-readable. Logged as an a2kit follow-up.
- **Moving type-not-registered to `UnknownTypeError` could surprise a `NotFoundError` catcher.** → Mitigated by the D4 catch-site audit task; same `kind="input"` keeps exit codes stable; entity-not-found (the common catch) is untouched.
- **Enricher purity is a convention the seam must not let slip.** → The protocol takes an already-read `EnrichContext` (doc + graph views), does no I/O itself, and returns data only; a test asserts an enricher that attempts a write/side-effect is rejected by construction (no writer handed to enrichers).
- **New `kay://attachment/...` uri scheme.** → It is a2kay-internal (returned by download, consumed by fetch_resource); not an OKF contract; documented in the glossary alongside `kay://entity/...`.

## Migration Plan

Pure additive + internal-refactor; no data migration. `EntityRead.meta` defaults `{}` (old callers unaffected). `DownloadResult.link` defaults `None`. Existing `format=link` callers that checked `not_implemented=True` still see a valid `DownloadResult` (now with `link` populated instead — the stub's `not_implemented` field is retired). Rollback = revert the change; no store schema bump (graph/search untouched).

## Open Questions

- **Ceiling constant location** — inline `1 MiB` in attachment helpers vs a named `WIRE_BYTES_LIMIT` in `core/attachments.py`. Lean: named constant next to `_MAX_ATTACHMENT_BYTES` (100 MiB store cap) so the two limits sit together and their relationship is legible.
- **Does `fetch_resource` need to resolve `kay://entity/...` too** (entity markdown), or only `kay://attachment/...`? Lean: **attachment-only** this change — entity markdown is already the `read` verb + the MCP entity resource; widening `fetch_resource` to entities duplicates that. Revisit if a link-to-entity use appears.
