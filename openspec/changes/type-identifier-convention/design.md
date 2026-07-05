# Design — Type identifier convention

## Context

Follow-up to `okf-type-rename`. That change correctly made `type` the OKF wire/frontmatter key but chose `entity_type` as the Python identifier for the builtin collision. This change replaces `entity_type` with the PEP 8 trailing-underscore form `type_`, matching the codebase's own `list_` precedent, so the quirk lives only where the technical blocker is (Python) and nowhere a human/agent reads.

## Decisions

### D-A — `entity_type` → `type_` (Python identifiers only)

The concept is `type`. In Python it is written `type_` (trailing underscore, PEP 8, as `list_`/`id_`/`class_`). This applies to every field, param, and local that currently spells the entity classifier `entity_type`. The Pydantic-aliased verb params become `type_: Annotated[str, Field(alias="type")]` — the alias keeps the **wire** key `type`, unchanged. Internal Python callers switch `entity_type=` → `type_=`.

### D-B — Layer boundary (where the quirk lives)

| Layer | Value |
|---|---|
| Frontmatter (storage of record) | `type` (unchanged — the invariant) |
| MCP wire key / JSON fields | `type` (unchanged) |
| DuckDB `node` column | `type` (renamed from `entity_type`) |
| Python identifiers | `type_` (renamed from `entity_type`) |

The quirk (`_`) is confined to Python identifiers. Everything read by a human or agent is clean `type`.

### D-C — DB column `entity_type` → `type`

DuckDB accepts `type` as an unquoted column (verified empirically), so no SQL quoting is introduced. The `node` table has no secondary index on the classifier column, so the migration is a guarded in-place `ALTER TABLE node RENAME COLUMN entity_type TO type` (no index drop/recreate, unlike the edge case). `SCHEMA_VERSION` bumps 4→5. The historical `kind`→`entity_type` guard is retargeted to `kind`→`type` so a pre-`okf-type-rename` DB migrates straight to `type`; a DB already on `entity_type` migrates via the new v4→v5 guard. The `_QUERY_WHERE_COLUMN = {"type": "entity_type"}` remap becomes identity and is deleted (the `query` verb's `where` key `type` now maps to the column `type` directly).

### D-D — `edge_type` stays

`edge_type` has no builtin collision, so it takes no quirk. The resulting pair `type_` (entity) / `edge_type` (edge) is faithful to the model: the entity's classifier is the bare, primary `type`; `edge_type` is the qualified variant on a different axis (per the glossary).

### D-E — Behavior-preserving

No wire, frontmatter, or logic change. Guards: full `make check` green (no carve-outs); graph reindex node/edge counts identical to pre-change. `type_` is not a builtin, so no `flake8-builtins` allowance.

## Risks / notes

- **Blast radius** ~578 sites, but purely mechanical. The one non-rename edit is deleting the now-identity `_QUERY_WHERE_COLUMN` remap and simplifying the `query` where-column resolution.
- **a2kit HTTP/spoke** binds by Python name, so that transport param becomes `type_` (was `entity_type`). Still the internal transport; the MCP surface and frontmatter stay `type`. Same a2kit follow-up already logged (teach the HTTP bridge to honor the `Field(alias="type")`).
- **ctx transport remap** (`services/jobs/ctx.py`) changes `type`→`entity_type` to `type`→`type_`.

## Migration

None for stored data (frontmatter unaffected; the DB is a rebuildable index migrated in place). Callers switch the Python kwarg `entity_type=`→`type_=` — acceptable pre-release.
