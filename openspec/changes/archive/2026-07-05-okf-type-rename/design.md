# Design — OKF type rename

## Context

Ruling: go OKF-native at full purity (`kind`→`type` everywhere, no `kind` retained) AND persist `type:` into entity frontmatter for real external-OKF readability. The word appears ~558× across ~39 files; two findings bound the *data* risk — the URI/link string embeds the type's value not the word "kind" (nothing stored moves), and today the classifier isn't in frontmatter. What's left is a large but mechanical code+wire rename plus a focused write-path/validation feature.

## Decisions

### D-A — Full purity (DECIDED)

Rename every occurrence of the classifier concept:
- **Wire:** MCP/HTTP param `type`; JSON response fields `type`.
- **Data classes:** `EntityURI.kind`→`.entity_type`; `RelationSpec.kind`→`.entity_type` ("which type this relation targets"); node/summary/ref classifier fields.
- **Internal vocabulary:** `KindSchema`→`EntityType`; `child_kind`→`child_type`; `valid_parents(child_type, …)`; `composition()`'s dict keys; `core/file_pattern.identify_kind`→`identify_type`; any `*_kind` helper. Aim: zero `kind` as the classifier anywhere.

`CheckName` gains `type_mismatch` (see D-C) and keeps the others.

### D-B — URI / link scheme unchanged (finding)

`kay://entity/<value>/<id>` / `[[<value>/id]]` embed the type's *value*, never the word "kind" — emitted strings are byte-identical. Only the `EntityURI` field *name* changes. No vault-data migration.

### D-C — Persist `type:` to frontmatter (DECIDED)

- **Write:** `create` writes `type: <type>` into the new entity's frontmatter. `move` (which re-resolves the path, possibly changing the type) rewrites `type:` to the new path-inferred type. `update` preserves it untouched.
- **Authority:** path-inference stays the source of truth. Read/index derive type from `file_pattern` exactly as today; the stored `type:` is a declared, OKF-readable mirror — never the authority.
- **Consistency:** a new `type_mismatch` validation check (parallel to `id_mismatch`): frontmatter `type:` present and disagreeing with the path-inferred type → finding; path wins. Absent `type:` is **not** an error (path is authoritative; a hand-authored file simply hasn't declared it). Default severity mirrors `id_mismatch`.

### D-D — `type` is a builtin; the wire mechanism is an early task

Python identifier for the value is `entity_type` (fields, locals, internal params). The **wire key must be `type`** (OKF). a2kit derives the tool-schema param name from the FastMCP signature, and the project has **no ruff builtins-allowlist**. So the first implementation task is to determine, empirically, the mechanism:
1. Preferred: `entity_type: Annotated[str, Field(alias="type")]` on the verb params — IF FastMCP surfaces the alias as the tool-schema property name. Verify against the generated MCP tool schema.
2. Fallback: the param is literally `type`, and `type` is added to ruff's `flake8-builtins` ignorelist (a naming-policy config, not a test carve-out) — in those function bodies, never call the `type()` builtin.

Confirm the emitted MCP tool schema shows `type` either way before renaming 558 sites.

**D-D resolved:** Chose the **preferred alias mechanism** — Python identifier `entity_type`, wire key `type` via `entity_type: Annotated[str, Field(alias="type")]`. No ruff builtins change needed. Verified empirically end-to-end through a2kit's real MCP path (`a2kit.schema._input_schema` builds a pydantic model keyed by the Python param name and calls `model_json_schema()`, which emits the alias as the property name; the MCP `_wrappers` rewrite carries the `Annotated[..., Field(alias=...)]` annotation onto the FastMCP-introspected `__signature__`). A FastMCP `Client.call_tool('create', {'type': 'project', 'id': 'p1'})` round-trip confirmed: the tool schema exposes the property as `type`, and FastMCP validates the wire `type` arg and binds it to the Python `entity_type` param. CLI note: a2kit's CLI builder keys the Typer flag off the Python param name, so the CLI flag is `--entity-type` (the alias is only lifted for help text) — this is out of OKF scope, which governs the wire/MCP param and the frontmatter key, both of which are `type`. A schema-assertion test on `create` (and a read verb) pins the emitted MCP property name to `type` (asserted against the real FastMCP tool schema via a2kit's TestClient, not a2kit's auxiliary `compute_schema` helper — the latter resolves hints WITHOUT `include_extras=True`, stripping the `Annotated` alias metadata, so it reports `entity_type`; only the MCP `__signature__`-introspection path FastMCP actually uses honors the alias).

**D-D corollary — the alias is honored on MCP only, not on the HTTP/`api`/spoke surface.** a2kit's FastAPI bridge (`_force_body_binding_for_wire_params`) wraps each wire param as `Body(embed=True)` keyed by the **Python** param name, and FastAPI's `Body` embed key ignores a nested `Field(alias=...)` (verified empirically). So the HTTP `api` surface — and the internal UDS **loopback spoke**, which posts JSON to that surface — bind the classifier as `entity_type`, while the agent-facing MCP surface binds it as `type`. The OKF external contract is the MCP surface (where OKF tools/agents connect), which is `type`. The HTTP/spoke is an a2kit-internal transport; it uses `entity_type` because the framework binds by Python name. Consequences: (1) the job-authoring `ctx` vocabulary is OKF `type=` on BOTH backends — `JobContext` (direct) and `LoopbackCtx` (spoke) each remap `type`→`entity_type` at their call boundary (`_to_python_kwargs`); (2) raw HTTP callers of the `api` surface send `entity_type`. Making the HTTP surface also expose `type` would require a small a2kit change to `_force_body_binding_for_wire_params` (preserve the alias in the `Body` marker) — out of scope for this a2kay change; noted for a follow-up if HTTP OKF-parity is wanted.

### D-E — Breaking API (statement)

Every classifier-taking verb (`create`, `read`, `move`, `query`, `download`, `describe`, `list`…) takes/returns `type`. Breaking for any caller; accepted — greenfield, pre-release.

### D-F — Full-purity finish: residual `kind` names + reason strings (DECIDED)

An audit showed the wire/frontmatter/column layer is already `type`/`entity_type`; the residue is in NAMES the mechanical rename skipped. Rename all of them to `type`: result models (`Kind*`→`Type*`), ontology verbs (`*_kind`→`*_type`), `UnknownKindError`→`UnknownTypeError`, the `kinds`/`kinds_registered` manifest fields, and the wire-visible reason strings (`child_kind_not_permitted`, `composition_unknown_kind`, `unknown_kind`, `wrong_kind` → `*_type`). Greenfield ⇒ reason-string contract changes are safe (no external consumer pins them). Grep-goal: zero `kind` as the entity classifier anywhere in `src`, verified by the glossary's law.

### D-G — `edge_kind` → `edge_type` (DECIDED)

The edge classifier is a different *axis* from the entity `type`, but it is still a classifier, and the glossary's law is "every classifier is a `type`." Rename the `Edge.edge_kind` field, the `edge` DuckDB column, all router/indexer sites, and `WalkEdge.edge_kind`. **Migration:** mirror the node `kind`→`entity_type` in-place migration — guard `if "edge_kind" in cols and "edge_type" not in cols: ALTER TABLE edge RENAME COLUMN edge_kind TO edge_type` — and bump `SCHEMA_VERSION` 3→4. The graph is a rebuildable index, so behavior-preservation is guarded by identical reindex node/edge counts. The **sole** surviving `kind` is the upstream a2kit a2effect `kind` ClassVar / `error:<kind>` audit string (effect category `input|auth|policy|infra|bug`) — a different vocabulary A2K does not own and cannot rename locally.

### D-H — Finding family unification + `schema` disambiguation (DECIDED)

- **Finding.** `Warning` and `Error` (validation.py) are structurally identical (`check`, `reason`) and their names shadow Python builtins AND collide with the raised `A2KayError` taxonomy (a validation `Error` is data, never thrown). Merge into one `Finding(check, reason)`; `ValidationResult.warnings`/`errors` keep the severity distinction by bucket. `SchemaFinding` (schema-level) and `GateViolation` (a new, gate-blocking finding) remain as graded, distinctly-named members — the glossary defines the family.
- **schema.** Pin the deliberate three-way distinction: `EntityType` = one type's definition; `entity_type` (`str`) = the classifier value; `meta_schema` = the JSON Schema that validates a type *definition*. No mass rename of `schema` locals (a `schema: EntityType` local is legitimate and distinct from the `str`), but correct any prose/docstring that conflates "schema" with the meta-schema.

### D-I — `docs/glossary.md` is the anchor (DECIDED)

One canonical name per concept, each defined in terms of the one above it (the spine: Vault → Entity → Type → EntityType / Field / Relation ⇩ Graph → Node / Edge(edge_type) / ref / wikilink / backlink; Validation → Check → Finding → Violation; Errors → typed error / effect category; Stores → Store / Ontology / meta-schema). Code is expected to match the glossary; it is the source of truth for future terminology review. Authored as part of this change.

## Risks / notes

- **Blast radius.** ~558 refs is large; the rename must be careful not to touch incidental English "kind" (there is essentially none left after `lean-ontology`, but grep-verify). The `type_mismatch` + persistence is the only behavioral change; everything else is a rename and must be behavior-preserving (the graph-reindex-identical check from earlier changes is the guard — node/edge counts unchanged).
- **Ordering.** Do the wire-mechanism spike (D-D) FIRST; it gates the param naming for every verb.
- **`move` type-rewrite.** Easy to miss — a `move` that changes the type must update the persisted `type:`, else it drifts and trips `type_mismatch`.

## Migration

None for stored data (URIs/links/frontmatter of any existing vault unaffected; greenfield anyway). Callers switch the param name — acceptable pre-release.
