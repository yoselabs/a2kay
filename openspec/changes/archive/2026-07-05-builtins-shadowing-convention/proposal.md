# Builtins shadowing convention

## Why

`type-identifier-convention` fixed the classifier's builtin collision but revealed the rule was applied unevenly. An authoritative scan (ruff `flake8-builtins`, currently **not enabled**) finds **45 builtin-shadowing arguments**: `id` (31 — the entity's *other* identity field, never quirked), residual `type` (13 — in `services/jobs/ctx.py` + `mcp_resources.py` the last change didn't reach), and `format` (1 — the `download` verb). Plus `entity_id` (31 occurrences) — the exact `id`-version of the `entity_type` smell. The root cause is that the lint rule which would force consistent handling is off, so collisions drift in silently.

The scan also clarified the *correct* rule: `A002` (arguments) fires but `A001`/`A003` (locals/fields) are clean, because a name shadows the builtin only as a **parameter or local** (there it blocks calling `id()`/`type()` in scope), never as a **field** (`node.id` is attribute access). So the quirk is context-determined, not blanket-Python.

## What Changes

- **`id` → `id_`** as a Python parameter/local (31 sites) and **`entity_id` → `id_`** (31). Wire, frontmatter, DB column, and model fields stay bare `id`. Wire-facing verb params get `id_: Annotated[str, Field(alias="id")]` so the wire key stays `id`.
- **`format` → `format_`** (download verb param) with `Field(alias="format")` — wire stays `format`.
- **Residual `type` → `type_`** in `services/jobs/ctx.py` + `mcp_resources.py` (13) — finishes `type-identifier-convention`. The job-facing `ctx` facade takes `type_`/`id_` (it is Python code) and remaps to wire `type`/`id` internally.
- **Model fields revert to bare** — `type_` *fields* on `Node`, `EntityURI`, `Hit`, `EntitySummary`, `EntityRef`, and the response models go back to bare `type` (a field never shadows; dropping the underscore also drops the now-unneeded `Field(alias="type")` on those fields). This makes `type` and `id` fields consistent (both bare) and matches the Contexts rule. Verb **parameters** stay `type_`+alias.
- **Enable ruff `flake8-builtins` (`A`)** in `select` — the systemic enforcement so the next `hash`/`input`/`next` collision is a lint error, not a silent smell. No per-file carve-outs (`ctx.py` uses `type_`/`id_`, not an ignore).
- **Glossary gains a Contexts section** — defines the contexts (storage / wire / index column / model field / Python param-local / qualified) and the rule: bare in data contexts, `_`-quirked only as a param/local, semantic prefix when qualified.
- **No wire/frontmatter/behavior change.** `type`, `id`, `format` stay the wire/frontmatter keys; storage stays canonical. Purely internal-identifier + lint-config, behavior-preserving.

## Capabilities

### New Capabilities
<!-- none -->

No capability changes: the `type`/`id`/`format` wire/frontmatter contract is unchanged, so there are no delta specs. Baseline specs contain no `entity_id`/`entity_type` (verified).

## Impact

- Affected code: ~45 shadowing arguments + ~31 `entity_id` + the `type_` field reverts, across `routers/*`, `services/*` (graph_indexer, validation, entity_reader, jobs/ctx), `mcp_resources.py`, `core/uri.py`, and all fixtures/tests. Plus `pyproject.toml` (`select` gains `A`) and `docs/glossary.md`.
- Field-vs-param safety: `A002` (enabled) guarantees every surviving param is quirked, so a mis-reverted param fails `make check`; the field reverts are on a bounded, enumerable set of classes and are caught by `ty` + tests.
- Non-goals: any wire/behavior change; renaming qualified identifiers (`parent_type`, `edge_type`, `parent_id`) which do not collide. a2kit's HTTP/spoke still binds by Python name, so those transport params become `id_`/`type_` — the same a2kit follow-up already logged.
