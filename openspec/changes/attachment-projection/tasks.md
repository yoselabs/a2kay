## 1. Remove upload (clears the deck; D7)

- [ ] 1.1 Delete the `entity.upload` verb + its in-process `conversion.convert()` caller (`routers/entity.py`), remove it from `EntityRouter.tools`, and delete `UploadResult` (`responses.py`) + `UploadModeError` (`typed_errors.py`) if unused elsewhere (grep first).
- [ ] 1.2 Delete/trim upload tests: `tests/routers/test_entity_attachments.py` upload cases, `tests/test_first_light.py` upload xlsx, audit-middleware `file`-redaction upload case, and drop `upload` from `tests/test_cli_parity.py`.
- [ ] 1.3 Update the surface invariant: drop `upload` from the CLI-only set in `tests/routers/test_mcp_surface.py` + `tests/test_mcp_surface_invariant.py`; add `upload` to the "does not exist on any surface" assertion. Keep the twelve-tool MCP set unchanged.
- [ ] 1.4 `make check` green (conversion module retained, upload gone).

## 2. Projection declaration (ontology-engine)

- [ ] 2.1 Tests-first: a type with a `projection` block round-trips through ontology YAML load/dump; the meta-schema accepts it and rejects a malformed one; a type without it loads as non-projecting.
- [ ] 2.2 Add `ProjectionSpec` (`source_role: str = "source"`) + `projection: ProjectionSpec | None = None` to `EntityType` (`core/schema.py`), mirroring the optional `shape`.
- [ ] 2.3 Round-trip in `services/ontology_store.py` (`_to_yaml`/`_from_yaml`, mirror the `shape` branch).
- [ ] 2.4 Add the optional `projection` property to `core/meta_schema.py` (`META_SCHEMA`) with a well-formedness rule.
- [ ] 2.5 Declare `projection` on the bootstrap `artifact` kind (`bootstrap/ontology/artifact.yml`).
- [ ] 2.6 `make check` green.

## 3. Index-as-queue (graph-index)

- [ ] 3.1 Tests-first: an entity with frontmatter `projection_status: pending` indexes into `node.projection_status`; `graph.query(where={projection_status:"pending"})` returns it; a pre-migration index gains the column in place.
- [ ] 3.2 Add the `projection_status` node column + guarded in-place `ALTER TABLE node ADD COLUMN projection_status` migration, bump `SCHEMA_VERSION` 5→6 (`services/graph_store.py`).
- [ ] 3.3 Project the frontmatter `projection_status` into the node row in `services/graph_indexer.py`; add `projection_status` to `_QUERY_WHERE_FIELDS`.
- [ ] 3.4 `make check` green + real-vault reindex still identical (no spurious status on existing entities).

## 4. Mark pending on projecting ingest (entity-attachments)

- [ ] 4.1 Tests-first: `create(type="artifact", file=<bytes>)` yields `projection_status: pending` and runs NO conversion inline; a non-projecting kind gets no status; an `update` with no new attachment does not re-mark pending.
- [ ] 4.2 In `routers/entity.py` create/update: when a new source attachment is stored AND the kind declares `projection`, set `projection_status: pending` in the same guarded write.
- [ ] 4.3 `make check` green.

## 5. The projection job + orchestration (attachment-projection)

- [ ] 5.1 Tests-first (light converter — html/xlsx, no docling model download): an `artifact` marked pending is projected → managed region holds the converted markdown, `projection_status: done`; re-projection is idempotent + preserves prose outside the region; a failed conversion → `projection_status: failed` + entity still listed; the `> [!warning]` callout heads a non-high-fidelity region.
- [ ] 5.2 Add a `project(entity_doc, attachment_path) -> ConversionResult`-shaped backend seam (thin, so a remote/worker backend can slot in later) reusing `conversion.convert` + `render_stub_body`; define the managed-region sentinels + an idempotent region-replace helper (`core/` or the projection service) preserving outside content.
- [ ] 5.3 Add `bootstrap/jobs/project_attachment.py`: `run(ctx, args)` resolves the entity by uri from args, locates the source attachment, projects, writes the managed region via `ctx.update`, sets `projection_status` done/failed. Reactive trigger on projecting-kind create/update (change-bus, uri passed as args) + a `schedule` backstop for stuck-pending.
- [ ] 5.4 Backstop reachability: expose a narrow `ctx.graph.pending()` (or list `query` on the spoke) so the scheduled sweep can enumerate `pending` uris; wire the trigger/schedule in the scheduler.
- [ ] 5.5 `make check` green (job e2e via the loopback spoke, single-writer serialized).

## 6. Projection-status enricher (read-enrichers)

- [ ] 6.1 Tests-first: a projecting entity's `read` reports `meta["projection"]` (status/engine/fidelity); a non-projecting entity has no `projection` key.
- [ ] 6.2 Add `_ProjectionEnricher` keyed on `projection_status` → `meta["projection"]`; register as `DEFAULT_ENRICHERS[1]` (`services/enrichers/`).
- [ ] 6.3 `make check` green.

## 7. Verification & close

- [ ] 7.1 `openspec validate --strict attachment-projection` + full `make check` green whole-tree, no carve-outs.
- [ ] 7.2 End-to-end: `create(type="artifact", file=<html>)` → (job runs) → `read` shows a projected body region + `meta.projection.status=done`. Confirms upload's replacement works.
- [ ] 7.3 Real-vault read-only smoke: reindex `~/Documents/Knowledge`, confirm no entity spuriously carries `projection_status` and node/edge counts unchanged.
- [ ] 7.4 Update `docs/backlog.md`: the whisper(audio)+RapidOCR(image) engines + offline-bake, and the multi-instance projection-worker role flag + remote backend, are the follow-ons.
- [ ] 7.5 Update project memory with the outcome.
