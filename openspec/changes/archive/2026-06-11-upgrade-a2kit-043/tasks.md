## 1. App composition (D1 — runtime-parameterized subclass)

- [x] 1.1 Extend `Components` (in `src/a2kay/app.py`) to also build and hold the five router instances (`ontology_router`, `entity_router`, `graph_router`, `admin_router`, `meta_router`) inside `build_components`; keep the job-harness path (which ignores routers) working.
- [x] 1.2 Rewrite `build_app` to define a per-call `App` subclass with `name = "a2kay"`, `routers = (…instances)` and `providers = ((T, factory), …)` closing over the `Components`; delete the imperative `a2kit.App("a2kay")` + `app.provide(...)` x4 + `app.add_router(...)` loop.
- [x] 1.3 Verify `src/a2kay/__main__.py` (`a2kit.run(build_app())`) needs no change; confirm `a2kit.run` import resolves under 0.43.

## 2. Operator surface (D2 — true CLI-only)

- [x] 2.1 In `src/a2kay/routers/admin.py`, change `_CLI` to `("cli",)` and pass it as `surfaces=_CLI` on every operator verb; remove all `visibility="cli"` kwargs.
- [x] 2.2 Delete the obsolete "a2kit has no CLI-only surface" comment block and the api-only-as-proxy rationale in `admin.py`; update the module docstring to state operator verbs are `surfaces=("cli",)` (off MCP and off API).
- [x] 2.3 Sweep `src/` for any other `expose=` / `visibility=` usage and convert to `surfaces=` (data verbs that were default-exposed should simply omit `surfaces=`).

## 3. Surface-invariant tests (D3)

- [x] 3.1 Rewrite `tests/test_cli_parity.py`: assert data verbs (ontology/entity/graph/meta) have `"mcp" in t.expose`; assert operator verbs have `"mcp" not in t.expose` AND `"api" not in t.expose`; drop the `t.expose == ("api",)` assertions and the "no CLI-only" comments. Keep `test_runtime_builds_against_composed_surfaces` (real `build()` path).
- [x] 3.2 Update `tests/routers/test_admin_jobs.py::test_job_verbs_are_off_the_mcp_agent_surface` to assert CLI-only (off mcp and api), matching the new operator surface.

## 4. Bug B verification (MCP name collision)

- [x] 4.1 Build the MCP server in-process (`build_mcp_server(build_app(...), code_mode=False)`); list tools and confirm `ontology.update` and `entity.update` resolve as **distinct** tool names (or that `runtime.build` would have failed loud via `_assert_unique_canonical_names`). Record the observed wire-name scheme (slug-qualified vs leaf) per the design Open Question.

## 5. Verify and close

- [x] 5.1 Run the full suite — `pytest` (target: 270 pass, prior skips unchanged).
- [x] 5.2 Run `make a2lint`, `ty`, and `openspec validate upgrade-a2kit-043 --strict`; all clean.
- [x] 5.3 Run a real CLI invocation (e.g. `a2kay admin health` against the sandbox vault). If it raises the typer-0.26 vendored-click "no active click context" error (bug C), record it as a non-blocking follow-up; do NOT gate this change on a green CLI invocation.
- [x] 5.4 Update `~/Documents/Knowledge/Agents/Claude/project_136_a2kay.md` with the upgrade outcome (a2kit 0.43.0 landed, bug B status, bug C status).
