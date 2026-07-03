## Context

a2kit ships as an editable dep (`../a2kit`) now at **0.43.0**. a2kay's composition predates ADR-0028 (0.42.0), so it uses three surfaces 0.43 removed: imperative `a2kit.App("name")` construction, `App.add_router(...)`, and the `expose=`/`visibility=` verb kwargs. Confirmed from a2kit source:

- `a2kit.App.__init__` raises `TypeError("App is abstract")` unless subclassed (`app.py:115`).
- Composition runs inside `__init__` via `_apply_class_authoring`, which reads the `routers` / `providers` **ClassVars** and accepts **instances as well as classes** (`app.py:237`: `router_cls() if isinstance(router_cls, type) else router_cls`).
- `App.provide()` survives as a runtime instance method (`app.py:349`); `a2kit.run`, `build_mcp_server`, `compose_default_surfaces` are all still exported.
- `expose=`/`visibility=` raise the language-default `TypeError` at decoration time (0.42.1). `surfaces=` is the sole placement axis; default is LISTED on mcp/api/cli; per-verb opt-out only.
- Slug-qualified canonical names + `_assert_unique_canonical_names` build-time backstop (`runtime.py:294,458`) replace the old bare-leaf MCP naming.

a2kay is **multi-instance**: `build_app(instance, vault_root, config_root)` builds a `Components` bundle at call time and its routers take constructor args (`AdminRouter(layout=…, graph=…)`). That is the one place the static-ClassVar model needs care.

## Goals / Non-Goals

**Goals:**
- a2kay imports, builds, and serves against a2kit 0.43.0 with no removed-API usage.
- Multi-instance runtime DI preserved (per-call vault/config still parameterize the app).
- Operator/audit verbs on the real `surfaces=("cli",)` surface: off MCP and off the HTTP API.
- MCP `update` collision (bug B) confirmed resolved.
- Full suite green; `make a2lint`, `ty`, `openspec validate --strict` clean.

**Non-Goals:**
- Resolving the typer-0.26 / vendored-click conflict (verify-and-flag only; follow-up if it blocks CLI invocation).
- Onboarding id-parsing defects (bugs A/D/E) — separate change.
- Any new capability or agent-facing behavior change beyond the audit-log surface tightening.

## Decisions

### D1 — Dynamic `App` subclass per `build_app` call (runtime-parameterized composition)

`build_app` defines a local `App` subclass closing over the per-call `Components`, with `routers`/`providers` as ClassVars holding **instances** and `(type, factory)` tuples:

```python
def build_app(instance, vault_root, config_root):
    c = build_components(instance, vault_root, config_root)
    class _Kay(a2kit.App):
        name = "a2kay"
        routers = (c.ontology_router, c.entity_router, c.graph_router,
                   c.admin_router, c.meta_router)
        providers = ((ValidationService, lambda: c.validation),
                     (OntologyStore,     lambda: c.ontology),
                     (GraphStore,        lambda: c.graph),
                     (AuditStore,        lambda: c.audit))
    return _Kay()
```

`build_components` is extended to also build and hold the five router instances (it already returns the `Components` dataclass and is reused by the job harness, which does not need the App).

**Why over alternatives:**
- *Static `routers = (OntologyRouter, …)` classes:* rejected — a2kay routers need constructor args; bare-class instantiation (`router_cls()`) would fail.
- *Module-level subclass + post-construction `add_router`:* rejected — `add_router` is removed; the only instance path is the `routers` ClassVar (or private `_register_router`, which we will not reach into).
- *`a2kit.testing.app_of(name, *routers)`:* rejected for production — it lives in the testing namespace.
- Dynamic subclass is cheap (`__init_subclass__` runs per call but is trivial) and is the idiomatic instance-composition path.

### D2 — Operator surface = `surfaces=("cli",)` (true CLI-only)

Per the user decision, operator verbs adopt the real operator surface 0.42.1 introduced rather than a faithful `expose=("api",) → surfaces=("api","cli")` port. The shared `_CLI` tuple becomes `surfaces=("cli",)`; the explanatory "a2kit has no CLI-only surface" comment block is deleted. This removes admin/audit verbs from the HTTP API entirely (they were already off MCP). Data verbs (ontology/entity/graph/meta) omit `surfaces=` → default LISTED on mcp/api/cli, unchanged behavior.

### D3 — Rewrite surface-invariant tests, do not port the workaround

`tests/test_cli_parity.py` and `tests/routers/test_admin_jobs.py` asserted the old "no true CLI-only; api-only as proxy" reality (`t.expose == ("api",)`). New invariants:
- data verbs: `"mcp" in t.expose`;
- operator verbs: `"mcp" not in t.expose` AND `"api" not in t.expose` (CLI-only);
- the existing real-`build()` regression test (`test_runtime_builds_against_composed_surfaces`) stays — it now also exercises the `surfaces=` path and the canonical-name uniqueness backstop.

`ToolDescriptor.expose` (derived mounted-surfaces tuple) is explicitly unchanged in 0.43, so reading `t.expose` remains valid.

## Risks / Trade-offs

- **typer-0.26 vendored-click breaks CLI at runtime (bug C)** → not in scope to fix; the migration's verify step runs a real CLI invocation. If it still raises "no active click context", capture as a follow-up change (resolve docling's typer cap or pin). The migration is judged complete on tests+lint+ty+MCP, not on a green CLI invocation, so this risk does not block.
- **Dynamic subclass per call defines a new class object each `build_app`** → trivial cost; no shared mutable class state because each closure is fresh. Watch only that `name` stays a ClassVar string (it is) so per-instance `self.name` assignment stays clean (`app.py:134`).
- **Canonical-name backstop may fail loud where the old code silently shadowed** → that is the desired outcome (bug B). If `_assert_unique_canonical_names` fires, it names both verbs; resolve by keeping slugs distinct (they already are) — no `canonical_name_override` expected to be needed.
- **audit-log behavior tightens (now off API too)** → intentional and spec'd in this change; no consumer relied on API-side audit reads.

## Migration Plan

1. Extend `build_components` to construct + hold the five router instances on `Components`.
2. Rewrite `build_app` to the dynamic-subclass form (D1); delete imperative `App(...)`/`provide`/`add_router`.
3. `admin.py`: `_CLI` → `surfaces=("cli",)`; strip the obsolete comments; convert all 18 kwargs.
4. Rewrite the two surface-invariant tests (D3).
5. Verify: `pytest` (270), `make a2lint`, `ty`, `openspec validate --strict`; build the MCP server in-process and confirm `ontology.update` and `entity.update` are distinct (bug B).
6. Run a real CLI invocation; record typer/click outcome (pass → done; fail → follow-up, non-blocking).

**Rollback:** revert the branch; no data/schema migration, no persisted state touched.

## Open Questions

- Does the 0.43 MCP surface emit the **slug-qualified** canonical name as the wire tool name, or the bare leaf with the backstop only guarding uniqueness? Either resolves bug B (distinct names, or loud build failure); the verify step records which, and whether `canonical_name_override` is ever needed for ergonomics.
