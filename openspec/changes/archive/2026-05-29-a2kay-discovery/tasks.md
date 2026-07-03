## 1. Discovery service (section assemblers)

- [x] 1.1 Create `src/a2kay/services/discovery.py` with one pure assembler per section, each taking the already-DI'd stores (OntologyStore, GraphStore, VaultLayout) and returning a typed section sub-model
- [x] 1.2 `copilot` assembler: read `.a2kay/prompt.md`; head-truncate to the L0 char budget, full at L1
- [x] 1.3 `user` assembler: read `Profile/me.md` (+ `Profile/me.distilled.md` when present and not a stub); fall back to kernel; empty/None when no profile
- [x] 1.4 `memory` assembler: N most-recently-touched entities from the GraphStore (index order / mtime); read `context.distilled.md` if present
- [x] 1.5 `skills` assembler: index `.a2kay/skills/` (names + one-line each); empty when absent
- [x] 1.6 `ontology` assembler: one line per registered kind — name + `file_pattern` + required-relation count
- [x] 1.7 `where_to_look` assembler: derive path hints from each kind's `file_pattern`
- [x] 1.8 `stats` assembler: per-kind node counts + total broken_refs from the GraphStore
- [x] 1.9 Stub-detection helper: treat a placeholder `*.distilled.md` as absent (graceful degradation)

## 2. Response models

- [x] 2.1 Add section sub-models + `IntroResult` to `src/a2kay/routers/responses.py` (optional per-section fields so the section filter and degradation return None cleanly; no loose `dict[str, Any]` returns — satisfy A2K011)
- [x] 2.2 Each list-bearing section carries a truncation signal (e.g. `shown`/`total`) for L0

## 3. MetaRouter + intro verb

- [x] 3.1 Create `src/a2kay/routers/meta.py` — `MetaRouter(a2kit.Router)`, slug `meta`, mirroring the existing router shape
- [x] 3.2 Implement `intro(sections=None, detail=False, max_entities_per_section=5)` as `@a2kit.read` + `@audited("meta.intro")`, returning `IntroResult`
- [x] 3.3 Write the self-orienting docstring/description: "call first to learn ontology, conventions, where things live" (the client-independent discovery nudge)
- [x] 3.4 Orchestrate section selection (all when `sections=None`, else the named subset) and apply the tier budget (L0 truncation by `max_entities_per_section` + prose head-truncate; L1 expands)
- [x] 3.5 `tools = (intro,)`; expose on MCP + API + CLI (default expose)

## 4. Wiring

- [x] 4.1 Register `MetaRouter` in `src/a2kay/app.py` after the foundation four; wire the `@audited` emitter
- [x] 4.2 Assert the ≤6 top-level router cap still holds (meta is the 5th)
- [x] 4.3 Add `context_distilled_path` property to `VaultLayout` if the `memory` assembler needs it

## 5. Tests

- [x] 5.1 `tests/test_discovery_service.py`: each assembler in isolation (present/absent/stub sources)
- [x] 5.2 `tests/test_meta_router.py`: default `intro` returns all sections; section filter narrows; ontology lists each kind once; stats sum to graph node count + broken_refs total
- [x] 5.3 Progressive disclosure: L0 truncates entity lists to `max_entities_per_section` and signals more exist; `detail=True` expands prose
- [x] 5.4 Graceful degradation: missing profile / stub distilled / empty vault still return a valid manifest, no exception
- [x] 5.5 Self-orienting description present; `intro` listed + callable with no `server.instructions` set
- [x] 5.6 L0 serialized-size guard (char ceiling ≈ 400-token target)
- [x] 5.7 CLI parity: `a2kay meta intro` resolves and returns the manifest

## 6. Quality gates

- [x] 6.1 `make a2lint` (static + rego + runtime), `ruff`, `ty` all green
- [x] 6.2 Full suite green (`uv run pytest -q`); `openspec validate a2kay-discovery --strict` clean
- [x] 6.3 Update `Projects/136-a2kay` memory with the discovery change + the deferred `server.instructions` decision
