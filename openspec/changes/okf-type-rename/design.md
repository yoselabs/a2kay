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

### D-E — Breaking API (statement)

Every classifier-taking verb (`create`, `read`, `move`, `query`, `download`, `describe`, `list`…) takes/returns `type`. Breaking for any caller; accepted — greenfield, pre-release.

## Risks / notes

- **Blast radius.** ~558 refs is large; the rename must be careful not to touch incidental English "kind" (there is essentially none left after `lean-ontology`, but grep-verify). The `type_mismatch` + persistence is the only behavioral change; everything else is a rename and must be behavior-preserving (the graph-reindex-identical check from earlier changes is the guard — node/edge counts unchanged).
- **Ordering.** Do the wire-mechanism spike (D-D) FIRST; it gates the param naming for every verb.
- **`move` type-rewrite.** Easy to miss — a `move` that changes the type must update the persisted `type:`, else it drifts and trips `type_mismatch`.

## Migration

None for stored data (URIs/links/frontmatter of any existing vault unaffected; greenfield anyway). Callers switch the param name — acceptable pre-release.
