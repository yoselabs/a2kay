# Type identifier convention

## Why

`okf-type-rename` made the entity classifier `type` on the wire and in frontmatter (OKF-native), but used `entity_type` as the Python identifier because `type` is a Python builtin. That was the wrong escape hatch: it promotes an implementation quirk into a second concept-name. `entity_type` reads like it could be a distinct thing; the concept is just **`type`**.

The codebase already established the right convention for exactly this problem — the entity *list* verb is `list_` (trailing underscore, because `list` is a builtin). Applying the same PEP 8 convention to `type` gives **`type_`**: it transparently says "this is `type`, minimally quirked" and does not invent a parallel term. `entity_type` was the inconsistent choice; `type_` is the consistent one.

Principle: a technical blocker (builtin collision) gets the minimal conventional quirk, confined to **only** the layer that has the blocker (Python identifiers). Every layer a human or agent actually reads — frontmatter, the MCP wire, the derived DB column — stays clean `type`.

## What Changes

- **Python identifier `entity_type` → `type_`** everywhere: dataclass/model fields (`EntityURI`, `Node`, `EntitySummary`, `EntityRef`, response models, …), function params, locals, and the Pydantic-aliased verb params (`type_: Annotated[str, Field(alias="type")]` — the wire key stays `type`).
- **DuckDB `node` column `entity_type` → `type`.** DuckDB accepts `type` as an unquoted column (verified); the `node` table has no secondary index on it, so a guarded in-place `ALTER TABLE node RENAME COLUMN entity_type TO type` + `SCHEMA_VERSION` bump suffices (the graph is a rebuildable index). This drops the `_QUERY_WHERE_COLUMN = {"type": "entity_type"}` remap — it becomes an identity mapping and is removed.
- **`edge_type` is unchanged** — it does not collide with a builtin, so it needs no quirk. The entity/edge pair becomes `type_` / `edge_type`: the entity's classifier is the bare, primary `type`; `edge_type` is the explicitly-qualified variant on a different axis.
- **Glossary updated** — the "`entity_type` is a deliberate distinct spelling" framing is replaced with: *concept = Type; written `type_` in Python (trailing-underscore convention, as `list_`) because `type` is a builtin — same value, not a different concept.*
- **No wire/frontmatter/behavior change.** The MCP param, JSON fields, and frontmatter key remain `type`; storage stays canonical `type`. Purely an internal-identifier + DB-column refactor, behavior-preserving.

## Capabilities

### New Capabilities
<!-- none -->

No capability changes: the `type` wire/frontmatter contract is unchanged, so there are no delta specs. Baseline specs contain zero `entity_type` mentions (verified) — nothing to sweep.

## Impact

- Affected code: ~242 `entity_type` sites across ~25 `src` files + ~336 across ~52 test files (mechanical). `graph_store.py` (column + SQL + migration), `core/uri.py`, `core/schema.py`, `core/links.py`, `services/*`, `routers/*` (+ `responses.py`), `services/jobs/ctx.py` (the `type`→`entity_type` transport remap becomes `type`→`type_`).
- Migration: `SCHEMA_VERSION` bump with a guarded `entity_type`→`type` node-column rename (and the historical `kind`→… guard retargeted so a pre-okf DB lands directly on `type`). No index churn (node has no secondary index).
- Non-goals: any wire/behavior change; renaming `edge_type` (no collision). a2kit's HTTP/spoke still binds by Python name, so that transport param becomes `type_` — the same a2kit follow-up already logged (make HTTP honor the `type` alias).
