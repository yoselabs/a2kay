## Why

The shipped `upload` verb converts one attached file **in-process, synchronously, universally** (attachment-pipeline / KB ADR 0021-0022). The dogfood eval showed that is wrong on three counts: parsing untrusted binary on the write path is an RCE surface; universal conversion is the minority case (most attachments are raw sidecars kept raw — B1 made them first-class); and a 155 MB call recording cannot be converted inside a verb. ADR 0033 ratified the replacement: **projection** — conversion becomes internal, selective, per-kind, and runs in the existing sandboxed job runtime, filling the entity body from its raw attachment. This change builds that orchestration. Per the scope decision it wires to the **converters we already ship** (docling/pandoc/markitdown/trafilatura); the new audio (whisper) and image (OCR) engines + their offline-bake are the immediate follow-on.

## What Changes

- **BREAKING — remove `upload`.** Delete the `entity.upload` verb, its in-process `conversion.convert()` caller, `UploadResult`, `UploadModeError`, and the raw/raw-md · artifacts/artifacts-md stub-entity model. Ingest is now `entity.create(type, file=bytes)` (B1) + projection. The conversion **engines** (`conversion/`) stay — they are the rented leaves projection invokes.
- **Per-kind projection declaration.** A kind may declare an optional `projection` on its `EntityType`, round-tripped through the ontology YAML and validated by the meta-schema. A kind without it behaves exactly as today. The `artifact` kind declares projection (docs/decks → the docling-family converters).
- **Index-as-queue.** Entities carry a `projection_status` (`pending | done | failed`) in frontmatter, projected into a new `node.projection_status` column (SCHEMA_VERSION 5→6) added to the query whitelist. `pending` is a query; running is in-memory; only `pending→done/failed` persists. The index **is** the queue — crash leaves `pending` → idempotent re-run.
- **Projection runs in the job sandbox.** Creating/updating a projecting-kind entity with a fresh source attachment marks it `pending` and (reactively, via the change bus) schedules a first-party projection job. The job reads the raw attachment, invokes the opinionated converter, writes the markdown into a **machine-exclusive managed body region** (idempotent; human prose outside it is preserved), and flips status. A scheduled backstop re-projects any entity stuck `pending` (crash recovery).
- **Projection-status enricher.** The projection-status enricher registers as the **second** entry on the surface-hardening read-enricher seam (`DEFAULT_ENRICHERS[1]`), surfacing `meta["projection"]` (status, engine, fidelity) on read.
- Non-high fidelity still surfaces the Obsidian `> [!warning]` callout — now at the head of the projected body region, not on a separate stub. Failed projection records `failed` + the reason, entity stays searchable.

## Capabilities

### New Capabilities
- `attachment-projection`: the per-kind projection declaration, the index-as-queue status model, the sandboxed projection job filling a managed body region, and the projection-status enricher.

### Modified Capabilities
- `attachment-pipeline`: REMOVE the upload/stub-entity requirements (upload verb gone); keep + reframe the converter-engine requirements (opinionated dispatch, fidelity, failed-still-produces) as the engine projection rents — no longer upload-framed.
- `entity-attachments`: `create`/`update` on a projecting kind with a new source attachment marks the entity `pending`; download/attachments otherwise unchanged.
- `graph-index`: a `projection_status` node column + query field; `pending` is queryable (the queue).
- `ontology-engine`: a kind may declare an optional `projection`, round-tripped and meta-schema-validated.
- `read-enrichers`: the projection-status enricher is the second registration on the pipeline.
- `mcp-surface`: `upload` no longer exists on any surface (it was CLI-only; the invariant's CLI-only set drops it).

## Impact

- Code: remove `entity.upload` + `UploadResult`/`UploadModeError`; `core/schema.py` (`ProjectionSpec` on `EntityType`), `services/ontology_store.py` + `core/meta_schema.py` (round-trip + validate), `services/graph_store.py` (SCHEMA_VERSION 6 + column + whitelist + migration), `services/graph_indexer.py` (project the status field), `routers/entity.py` (mark pending on projecting create/update), `services/enrichers/` (projection-status enricher), new `bootstrap/jobs/project_attachment.py` + trigger/scheduler wiring, bootstrap `artifact` ontology gains `projection`.
- Deps: none new (existing converters only). Whisper/OCR engines + offline-bake deferred (follow-on).
- Deploy: no new baked asset this change. Managed body region is machine-exclusive; single-writer + WriteGuard serialize the job's `ctx.update` against interactive writes.
- Builds on: ADR 0033, B1 `entity-attachments` (create-with-file), Change-A job sandbox, surface-hardening enricher seam.
