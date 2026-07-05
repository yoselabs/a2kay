# OKF type rename

## Why

A2K goes OKF-native on entity classification: OKF's one required classifier is **`type`** (a2kay calls it `kind`). Two goals: (1) the vocabulary A2K exposes is OKF's, not a private synonym — no `kind` retained anywhere; and (2) A2K entities **self-declare `type:` in frontmatter** so an external OKF tool can read the vault directly (real interop, not just an internal rename).

A finding scopes the data risk down: the `kay://entity/<value>/<id>` URI and every `[[value/id]]` link embed the type's *value* (`project`), not the literal word "kind" — so stored URIs and links do not change.

## What Changes

- **`kind` → `type` everywhere (full purity).** The wire surface (MCP/HTTP params, JSON response fields), data classes (`EntityURI`, `RelationSpec`, node/summary/ref classifier fields), AND internal graph vocabulary — `KindSchema`→`EntityType`, `child_kind`→`child_type`, `valid_parents(child_type)`, `composition()`'s keys. No occurrence of the word `kind` remains as the classifier. The wire/frontmatter key is `type`; the Python identifier is `entity_type` where the `type` builtin can't be used.
- **Entities self-declare `type:` in frontmatter.** `create` writes `type: <type>` into the entity's frontmatter; `move` rewrites it to match the re-resolved path. Path-inference stays **authoritative** (read/index still derive type from `file_pattern`); the stored `type:` is the OKF-readable declaration.
- **New `type_mismatch` consistency check.** If an entity's frontmatter `type:` disagrees with its path-inferred type, validation raises a `type_mismatch` finding (mirrors the existing `id_mismatch` check; path wins). Absent `type:` is not an error (path is authoritative).
- **URI/link strings unchanged** — only the `EntityURI` field *name* changes. No vault-data migration.
- **Breaking API, accepted** (greenfield, pre-release): callers send/receive `type`.

## Capabilities

### New Capabilities
<!-- none -->

Two capabilities gain **new requirements** (delta specs); the rest change only their **vocabulary** (`kind`→`type`), handled by the mechanical code + baseline-spec-prose sweep, not per-requirement deltas — delta-spec'ing ~168 illustrative `kind` mentions would be disproportionate.

- `entity-crud` **(delta)**: adds "entities self-declare `type:` in frontmatter" (`create` persists it, `move` rewrites it, path stays authoritative). Also vocabulary-swept (param `type`).
- `validation-service` **(delta)**: adds the `type_mismatch` check.
- `ontology-engine`, `graph-index`, `mcp-surface`, `discovery-handshake` **(vocabulary sweep only)**: `KindSchema`→`EntityType`, classifier fields/params → `type`; no new requirements, so no delta specs — the baseline prose is renamed mechanically.

## Impact

- Affected code: essentially the whole `kind` surface (~558 refs / ~39 files) — routers, `core/uri.py`, `core/schema.py` (`EntityType`, `RelationSpec`), `core/file_pattern.py` (`identify_kind`→`identify_type`), `services/*` (indexer, validation, ontology_store), response models, meta-schema, all fixtures/tests, and the bootstrap YAML (no `kind` key there, but `describe`/intro vocabulary). Plus the write-path `type:` persistence + the `type_mismatch` check.
- Open implementation question (early task): how the wire param surfaces as `type` — either `entity_type: Annotated[str, Field(alias="type")]` if FastMCP honors it in the tool schema, or the param is literally `type` with a scoped ruff `flake8-builtins` allowance. The wire key MUST be `type`; the mechanism is determined empirically.
- Non-goals: any B2 work; changing path-as-identity (path stays authoritative — `type:` is declared-but-checked, not the source of truth).
