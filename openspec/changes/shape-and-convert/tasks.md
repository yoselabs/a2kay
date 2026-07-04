# Tasks — shape-and-convert

Tests-first (AGENTS.md §2). Whole-codebase `make check` green, no carve-outs (§1). Async verbs via `asyncio.run`, not pytest-asyncio.

## 1. Shape on the schema (core)
- [ ] 1.1 Write tests: `Shape` literal + `KindSchema.shape` field; `effective_shape()` infers `leaf` when the pattern basename carries `{id}`/`{slug}`/`{n...}`, `container` otherwise; covers `Projects/{id}-{slug}/README.md` → container and `{parent_path}/decisions/{n:04}-{slug}.md` → leaf.
- [ ] 1.2 Add `shape: Shape | None = None` to `KindSchema` (`core/schema.py`) and the `effective_shape()` helper. Keep it a frozen-dataclass field with a default so existing construction sites are unaffected.

## 2. Ontology-store round-trip
- [ ] 2.1 Write tests: a kind with `shape: container` dumps `shape:` and reloads equal; a kind with no `shape` loads with `shape=None` and infers correctly.
- [ ] 2.2 Round-trip `shape` in `services/ontology_store.py` (`_to_yaml` emits it when set; `_from_yaml` reads `raw.get("shape")`).

## 3. Consistency finding (validation service)
- [ ] 3.1 Write tests: a declared `shape` disagreeing with its `file_pattern` yields a `schema_shape_mismatch` finding from `validate_vault` (warn-class); an agreeing or absent shape yields none.
- [ ] 3.2 Add the `schema_shape_mismatch` check beside the existing Change 1 `file_pattern`↔cardinality consistency check (`services/validation.py`); register the `CheckName`/severity.

## 4. Childless-guarded convert (entity router)
- [ ] 4.1 Write tests: container→leaf convert with a child present fails `downgrade_not_childless` and does not relocate the file; container→leaf when childless relocates and preserves id; leaf→container and same-shape convert are unaffected; `force` does not bypass the childless guard.
- [ ] 4.2 In `entity.convert` (`routers/entity.py`): when source effective shape is `container` and target is `leaf`, reindex synchronously and query the graph for children; block with `ValidationError(reason="downgrade_not_childless", ...)` listing child ids if any exist. Leave the existing `if_version`/`force` and relocation logic otherwise intact.

## 5. Bootstrap ontology declares shape
- [ ] 5.1 Write/extend a test asserting every shipped kind declares an explicit `shape` and `validate_vault` reports no `schema_shape_mismatch` on the bootstrap ontology.
- [ ] 5.2 Add explicit `shape:` to every kind in `bootstrap/ontology/*.yml` and the mirrored `.a2kay/ontology/*.yml` (container: project, research, scoping_doc, profile, person, note, artifact, raw_signal as their patterns dictate; leaf: adr, timeline as their patterns dictate — set each to match its own `file_pattern`).

## 6. Surface + integration
- [ ] 6.1 Surface `shape` in `intro`/`ontology.describe` output (whatever already renders kind schema); add/extend a test.
- [ ] 6.2 Run `make check` — full green, no carve-outs. Run `openspec validate shape-and-convert --strict`.
