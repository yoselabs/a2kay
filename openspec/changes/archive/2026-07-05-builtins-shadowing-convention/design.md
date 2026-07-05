# Design — Builtins shadowing convention

## Context

Generalizes `type-identifier-convention` into a context-determined rule for every builtin-named identity concept (`type`, `id`, `format`), and makes it self-enforcing via ruff. The scan finding — `A002` (arguments) fires but `A001`/`A003` (locals/fields) are clean — is the evidence for the rule: a name shadows the builtin only as a parameter/local, never as a field.

## Decisions

### D-A — Context-determined spelling (DECIDED)

An identity concept whose canonical name is a Python builtin is:
- **bare** (`type`, `id`, `format`) in every *data* context — frontmatter, wire/JSON, DB column, and **model field** (attribute access never shadows);
- **`_`-quirked** (`type_`, `id_`, `format_`) only as a **function parameter or local** (there it shadows the builtin in scope);
- **semantically prefixed** when *qualified* relative to another node (`parent_type`, `edge_type`, `parent_id`) — no collision, no quirk.

Where a parameter is also a wire name (an a2kit verb param), reconcile with a Pydantic alias: `id_: Annotated[str, Field(alias="id")]` → Python `id_`, wire `id`.

### D-B — `id` gets the `type` treatment (DECIDED)

`id`/`entity_id` → `id_` as params/locals; wire-facing verb params add `Field(alias="id")`. Model **fields** `id` are already bare — unchanged (no touch to the hundreds of `.id` accesses). `entity_id` (the entity's own id, over-qualified to dodge the builtin) → `id_`; genuinely-qualified `parent_id`/`source`/`target` stay.

### D-C — `format` → `format_` (DECIDED)

The `download` verb param `format` → `format_: Annotated[str, Field(alias="format")]`; wire stays `format`.

### D-D — Residual `type` params + `ctx` facade (DECIDED)

`services/jobs/ctx.py` and `mcp_resources.py` still bind bare `type`/`id`. These are Python code, so they take `type_`/`id_`. `ctx` is a job-facing facade (not an a2kit verb, no alias layer) — its methods are `ctx.read(type_=…, id_=…)` and it remaps to wire `type`/`id` when it invokes verbs over the spoke. A job author writing `ctx` code is writing Python and gets the same quirk as any other Python code; consistency over marginal call-site prettiness.

### D-E — Model fields revert to bare (DECIDED)

`type_` *fields* on `Node`, `EntityURI`, `Hit`, `EntitySummary`, `EntityRef`, and response models revert to bare `type` (dropping the `Field(alias="type")` on those fields — the field name is now the wire name). Rationale: a field never shadows the builtin (`A003` clean), so the quirk was unnecessary; reverting also removes alias cruft and makes `type` fields consistent with the already-bare `id` fields. Verb **parameters** keep `type_`+alias. This is a small, deliberate correction of `type-identifier-convention`'s over-application, not new drift.

### D-F — Enable ruff `flake8-builtins` (`A`) (DECIDED)

Add `A` to `[tool.ruff.lint] select`. Under D-A this is clean: `A002`/`A001` are satisfied (params/locals quirked), `A003` is satisfied (fields bare). No per-file-ignores — that would be a carve-out, forbidden. If `A003` unexpectedly flags a legitimately-bare field, fall back to `select = A001, A002` and record why (but the scan shows `A003` clean today). The rule is the durable enforcement: the next builtin collision (`hash`, `input`, `next`, `filter`) becomes a lint error at author time.

### D-G — Behavior-preserving

No wire/frontmatter/logic change. Guards: `make check` green (now including the new `A` rule, no carve-outs); graph reindex node/edge counts identical. `type_`/`id_`/`format_` are not builtins.

## Risks / notes

- **Field-vs-param sweep.** The one subtlety is reverting `type_` *fields* while keeping `type_` *params*. Mitigation: the field set is a bounded, named list of classes; `A002` (now enabled) fails `make check` if a *param* is wrongly de-quirked; `ty` + tests catch a mis-typed field access. Grep-verify at the end.
- **CLI flags.** a2kit derives the CLI flag from the Python param name, so operator-CLI flags become `--id-`/`--format-` (as `--type-` already did) — out of OKF scope (CLI is operator-facing; wire/frontmatter, which OKF governs, stay `id`/`type`/`format`).
- **HTTP/spoke** binds by Python name → those transport params become `id_`/`type_`. Same a2kit follow-up already logged (teach the HTTP bridge to honor the alias).

## Migration

None for stored data. Callers switch Python kwargs `id=`→`id_=`, `format=`→`format_=` — acceptable pre-release. The wire, frontmatter, and DB columns are untouched.
