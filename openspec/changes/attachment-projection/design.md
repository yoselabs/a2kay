## Context

Change 4 (B2) of the sequence, ratified by **ADR 0033** (rent leaf converters, own projection). Grounding facts (from the code map):

- **Conversion module** (`conversion/`) is intact and reusable: `dispatch.convert(path)` never raises, walks a per-format fallback chain, returns `ConversionResult{body_markdown, engine, fidelity∈{high,partial,failed}, lost, warnings}`; `render_stub_body` prepends the `> [!warning]` callout for non-high fidelity; `fidelity.grade` is a cheap heuristic. Engines: docling(pdf), pandoc(docx), markitdown(pptx/xlsx), openpyxl/trafilatura/html2text. **No audio/whisper or image/OCR engine exists** (ADR 0033's new slots — deferred).
- **upload** (`entity.py:459-529`, `surfaces=_CLI`) calls `conversion.convert` in-process and writes a *stub entity* with singular `attachment:` frontmatter. Removed here.
- **Jobs sandbox** (Change A): trust-gated subprocess + `setrlimit` + timeout + STDIN args (≤64KiB); jobs reach only entity/graph verbs over the UDS spoke via the `ctx` facade (`read/list/create/update/delete/move/write_distilled`, `ctx.graph.{backlinks,broken_refs,walk}`, lazy `ctx.llm`). Invoked via `admin.run_job` (CLI), the `JobScheduler` (`tick` for schedules, `on_change` for triggers off the change bus). `profile_regen` is the closest analog: a job that reads context and writes a body (`ctx.write_distilled`). Writes funnel through the real routers → validation + `@serialized_write`/WriteGuard.
- **Graph** (`graph_store.py`, SCHEMA_VERSION 5): node columns `uri,type,id,title,path,content_hash` — **no status column**. `query_nodes` whitelists `where` keys to `{type,id,title,path}` (`_QUERY_WHERE_FIELDS`), values bind as `?`. Migrations do guarded in-place `ALTER`.
- **Enricher seam** (surface-hardening): `DEFAULT_ENRICHERS=[ATTACHMENTS_ENRICHER]`; the docstring already reserves slot 2 for projection-status. `EnrichContext` = `{type_,id_,doc,graph,uri}`, no writer.
- **EntityType** (`core/schema.py`) declares `file_pattern/fields/relations/shape/when_to_use/composition`; round-trips through `ontology_store._to_yaml`/`_from_yaml` (mirror the optional `shape` branch) and is meta-schema-validated (`core/meta_schema.py`, non-exhaustive).

## Goals / Non-Goals

**Goals:**
- Replace `upload` with `create(file=)` (B1) + projection: raw attachment in, body projected from it, asynchronously, sandboxed.
- A kind opts in via a declared `projection`; `artifact` is the first, using existing converters.
- The graph index is the durable queue (`projection_status` column); crash-safe + idempotent.
- Projection fills a **machine-exclusive managed body region**; human prose is preserved.
- Projection status is a read-enricher (`meta["projection"]`).
- `make check` green whole-tree, tests-first, no new dep.

**Non-Goals:**
- **Audio (whisper) + image (OCR) engines and their offline-bake** — the immediate follow-on (scope decision: orchestration-first). No new baked asset here.
- **Multi-instance projection-worker role flag / remote projection backend** — scale, future (ADR 0033 "scale=future"); keep the backend seam clean but ship the local path only.
- **`upload` back-compat / migration of existing stubs** — A2K owes the legacy KB nothing (greenfield); remove outright.
- Re-projection as an agent verb (reconversion stays a migration concern; the backstop sweep + re-attach cover the real cases).

## Decisions

### D1 — `projection` is a declared, optional `ProjectionSpec` on `EntityType`
Add `projection: ProjectionSpec | None = None` (mirrors the optional `shape`). `ProjectionSpec` is minimal — `source_role: str = "source"` (which attachment feeds the body) — because the *converter* is already chosen by the attachment's format in `dispatch.convert`; the kind only declares *that* it projects and *from which* attachment role. Round-trips through `ontology_store` (a `projection` YAML block) and gains a `projection` property in the meta-schema (optional object). *Alternative rejected:* naming an explicit engine per kind — redundant with format dispatch and brittle; "ship flexible" (ADR 0033) says declare intent, let dispatch pick.

### D2 — status is files-canonical frontmatter, projected into a queryable node column
The source of truth is a frontmatter `projection_status` (`pending|done|failed`) on the entity (a2kay is files-canonical). The indexer projects it into a new `node.projection_status` column (SCHEMA_VERSION 5→6, guarded `ALTER TABLE node ADD COLUMN projection_status`), added to `_QUERY_WHERE_FIELDS` so `graph.query(where={projection_status:"pending"})` lists the queue cheaply. Only `pending→done/failed` is ever written (2 writes/entity, never per-tick). *Alternative rejected:* a separate SQLite/broker queue — the index already durably records every node; ADR 0033 D-C.

### D3 — marking pending happens in the same write that stores the source attachment
When `create`/`update` stores a **new** source attachment on a kind whose schema declares `projection`, the same write sets `projection_status: pending` in frontmatter (under WriteGuard, one write). No projection runs inline (that's the RCE/latency the change exists to remove). *Edge:* updating a projecting entity *without* a new attachment does not re-mark pending (no-op).

### D4 — projection runs in the job sandbox, reactively, with a scheduled backstop
A bootstrap job `project_attachment` is **trigger-wired** on the change bus for projecting kinds' create/update events; the trigger passes the changed `node_uri` as job args (JSON over STDIN, well under 64KiB). The job: resolves the entity via `ctx.read`, locates the source attachment, runs `conversion.convert(attachment_path)`, and writes the result into the managed body region via `ctx.update`, setting `projection_status: done` (or `failed` + reason). Because the job writes through the spoke → the real `update` verb → reindex, the node column updates and status is durable. A **scheduled sweep** (`schedule` in the job meta) re-projects any entity left `pending` (crash between mark-pending and the job completing) — the index-as-queue backstop. *Reachability note (verify at apply):* the sweep needs to enumerate `pending` entities from inside a job; today `ctx.graph` exposes backlinks/broken_refs/walk but not `query`. Resolve by exposing a narrow `ctx.graph.pending(type?)` (or listing `query` on the spoke) — the reactive path (args-carried uri) does not need it, only the backstop does. *Alternative rejected:* run projection inline in the verb — the core anti-pattern.

### D5 — the managed body region is machine-exclusive and idempotent
The projected markdown lives between explicit sentinels — `<!-- a2kay:projection start -->` … `<!-- a2kay:projection end -->`. Projection **replaces the whole region** each run (idempotent; re-projection is safe), and preserves everything outside it (human notes above/below survive). The non-high-fidelity `> [!warning]` callout goes at the region head (reusing `render_stub_body`). Machine-exclusive: the region is owned by projection; a human editing inside it will see it overwritten on the next projection (documented; the reconciler surfaces out-of-band edits). *Alternative rejected:* the whole body is machine-owned — loses human annotation, and the eval's calls have a human transcript body + audio sidecars, so body must be co-editable.

### D6 — projection-status enricher is `DEFAULT_ENRICHERS[1]`
A `_ProjectionEnricher` keyed on the `projection_status` frontmatter field emits `meta["projection"] = {status, engine?, fidelity?}` (engine/fidelity read from the frontmatter `projection` block the job records). Registered second in `DEFAULT_ENRICHERS`; pure, read-only, exactly the seam surface-hardening built. Field-keyed → only projecting entities carry it.

### D7 — remove `upload`, keep the converter engine
Delete the verb, `UploadResult`, `UploadModeError`, the stub-writing path, and their tests; drop `upload` from the surface invariant's CLI-only set. The `conversion/` module, its dispatch table, fidelity grading, and `render_stub_body` **stay** — projection is now their sole caller. The old attachment-pipeline capability's upload/stub requirements are REMOVED; its converter-engine requirements are MODIFIED to drop the upload framing.

### D8 — projecting kind for this change is `artifact`; converter scope is what we ship
`artifact` (documents/decks) declares `projection` and projects via docling/markitdown/pandoc/trafilatura — all already shipped. Tests use a **light** converter (html/xlsx) to avoid docling's heavy model download in CI. The `call` kind (audio→whisper) and image OCR arrive with their engines in the follow-on. The projection backend is written behind a small seam (a `project(entity, attachment)` function) so a remote/worker backend can slot in later without touching the orchestration.

## Risks / Trade-offs

- **A projecting create now triggers async work; the body is empty until the job runs.** → Acceptable and surfaced: `meta.projection.status=pending` tells the reader it's coming; the enricher makes the latency legible rather than hidden.
- **Managed-region overwrite could clobber a human edit inside the sentinels.** → Documented machine-exclusivity + the reconciler flags out-of-band drift; humans write outside the region (the common case: transcript prose + projected structure).
- **Trigger + backstop could double-project (reactive fires, sweep also picks it up).** → Idempotent by construction (D5 region-replace) and the in-flight set in the scheduler (`_in_flight`) de-dupes concurrent fires; a double run yields the same bytes.
- **`ctx` cannot query `pending` today.** → D4 mitigation (narrow `ctx.graph.pending`); the reactive path is unaffected. Flagged as the one apply-time reachability task.
- **Removing `upload` breaks any caller/test using it.** → Greenfield, no back-compat owed; the change deletes upload tests and updates the surface invariant in the same commit; `make check` is the backstop.
- **SCHEMA_VERSION bump on a populated index.** → Guarded in-place `ALTER ADD COLUMN` (nullable, default `NULL`); the graph is rebuildable anyway (`admin.reindex`), so worst case is a re-derive.

## Migration Plan

Additive schema (nullable column) + verb removal; no data migration (greenfield). Deploy = ship; first read of a projecting entity created pre-change simply has `projection_status` absent (treated as "not projecting" until re-created via `create(file=)`). Rollback = revert; the nullable column is harmless if left, or dropped on the next full reindex.

## Open Questions

- **Failure/retry policy for a projection job that errors** (converter raises vs returns `failed`). Lean: converter `failed` → `projection_status: failed` + fidelity/warnings recorded, no retry (matches "failed conversion still produces entity"); an unexpected job crash → stays `pending` → the backstop retries once, then marks `failed` to avoid a hot loop. Settle in apply.
- **Does `update` with a *replacement* source attachment re-project?** Lean: yes — a new attachment on a projecting kind re-marks `pending` (D3 covers create + attachment-bearing update uniformly).
- **`ctx.graph.pending` shape** (all pending vs per-type) — decide with the backstop-sweep task; minimal is "all pending uris".
