Each phase is a green step: `make check` passes before moving on. Phases 1–7 may
land as separate follow-on changes under this umbrella; kept here as one ordered
backlog. **Test-first** throughout (AGENTS.md §2). The fitness function for the
whole program: `grep -r a2kit src/a2kay` returns nothing.

## 0. Freeze a2kit + baseline the surfaces to preserve

- [x] 0.1 Stop co-developing a2kit; pin it as a read-only vendor (record the frozen
  ref). No a2kit edits land while this program runs.
  **Frozen ref: `ea116a25d6e620a6b75fbea35b90a5e40ffead88`** (a2kit `main`, clean tree,
  2026-07-15). Path dep `{ path = "../a2kit", editable = true }` stays until Phase 7;
  the freeze is a discipline (no behaviour edits land) — Phase 2a *moves* `a2effect`
  out of the a2kit repo, which is promotion, not an a2kit edit.
- [x] 0.2 Snapshot the four preservation surfaces as tests, BEFORE any swap:
  (A) `jobsdk` ctx public surface; (B) agent-facing error envelopes; (C) the tool-call
  telemetry/audit-label shape; (D) `serve_services` set + ordering.
  → `tests/test_preservation_surfaces.py` (7 tests, green). Surface D's runtime
  teardown is additionally covered e2e by the scheduler/fs-watcher/serve-runs-jobs tests.

## 1. Retire the a2kit lint Definition-of-Done (own change, spine untouched)

- [x] 1.1 Encode the survivable intent as import-linter contracts. **Finding:** the
  three `a2kit lint` invocations enforced almost nothing a2kay-specific — `static`'s
  rules are a2kit-DSL-structural (surface manifests, DI-factory patterns, the
  typed-extras namespace), the layer DAG (AK200) resolved every a2kay module to
  no-unit (its manifest only covers `a2kit.*`), AK214 was disabled, and `rego`/`runtime`
  introspect the a2kit App. All die with the App. The genuine survivable intent is
  a2kay's OWN layering, which a2kit never enforced here → encoded in
  `pyproject.toml` `[tool.importlinter]`: (1) spine isolation — `core`/`routers` never
  import `a2kay.app` (protects the strangler: build_components stays the one root);
  (2) `core` never imports `routers`. Both KEPT.
- [x] 1.2 Replaced the `a2lint` Makefile target with `archlint` (`lint-imports`);
  `check: lint typecheck archlint test`, zero `a2kit lint` in the Makefile. a2kit still
  imported by prod code — that's Phase 7. (import-linter added to the dev group.)

## 2. Ship the wire shelf packages (`lean-wire` / `page-tsv` / `mcp-result-wire`)

- [x] 2.1 **Newline bug fixed (rides along):** `lean-wire` now hand-rolls the codec
  (drops stdlib `csv`), escaping `\`/`\t`/`\n`/`\r` per cell so one record is always
  exactly one physical line. Ported `encode_tsv` + `PruneEmpty`/`prune_dict`/
  `dump_model_for_wire` into `packages/lean-wire` (pydantic+stdlib T0 leaf), golden-bytes
  tests **inside** (16 green). Scalar rendering preserved byte-for-byte (bool→`True`/`False`);
  the ONLY behaviour change is the escaping. On the `work/a2kay` shelf worktree.
- [x] 2.2 Shipped `page-tsv` (shelf, on `lean-wire`): `Page`/`Response` + inference
  (`infer_format_hint`/`build_encoding_plan`/`EncodingPlan`/`is_basemodel`) + the
  consumer-aware `render(value, consumer, *, plan)` + the after-the-fact encoders
  (`render_plain`/`encode_page_tsv_dict`/`encode_envelope`) + `format_response`. The whole
  wire format in one owner; `consumer` is a caller parameter (no sniffing, no drift). 17
  tests green (incl. the consumer-parameter invariant). On the `work/a2kay` worktree.
- [x] 2.3 Shipped `mcp-result-wire` (shelf, on `page-tsv` + `fastmcp`): `FormatRoutingMiddleware`
  (re-derive `content` from a per-tool `EncodingPlan` via page-tsv, llm-only) + `ListViewMiddleware`
  (field-projection/pagination). Generalized from a2kit's `packages/mcp`: ListView takes an explicit
  `settings` registry instead of sniffing `tool.meta["a2kit"]`, so it is framework-neutral. 7
  FastMCP-in-memory tests. First FastMCP-coupled shelf package. On the `work/a2kay` worktree.
- [~] 2.4 Consume the shelf packages from all NEW code. Leave existing router imports on
  a2kit's formatter — repoint is coupled to the spine swap (Phase 3). All packages pre-1.0,
  co-developed via an **uncommitted** path override (shelf ESCAPE-HATCH); tags cut at end
  of Phase 7. (lean-wire + page-tsv live on the `work/a2kay` shelf worktree, unmerged.)

## 2a. Promote `a2effect` off a2kit (prerequisite for zero-a2kit; own change)

- [ ] 2a.1 Promote `a2effect` (a2kay's `AppError` base) to the shelf. **Decision (user, 2026-07-15):
  promote WHOLE / verbatim** — a2effect is already a clean, standalone, pydantic-only package
  (zero real a2kit imports); move it as-is (errors+envelope+translate+raises+enrichers+`_lint`),
  MOVE-not-rebuild, its `a2lint.rules` entry-points riding along inert-but-available. **Sequencing
  hazard (found in Phase 3 discovery):** a2kay must NOT repoint `from a2effect import AppError` to
  the shelf while it still routes errors through a2kit's App dispatcher — a2kit does
  `isinstance(exc, AppError)` against the a2kit-repo AppError, so a shelf-AppError subclass would
  break the error-envelope mapping (Invariant B). → **author on the worktree now; do the a2kay
  repoint only once a2kay owns its own error→ToolResult middleware (during/after Phase 3).**
  a2kay's only a2effect import site: `core/typed_errors.py:18`.

## 3. Strangle the spine — FastMCP path beside the App path

**Mapped approach (from Phase-3 discovery; the shelf side is DONE — all 3 wire packages
green on `work/a2kay`). The remaining work is a2kay-side `fastmcp_server_from_components`:**
The strangler POC (`scratchpad/strangler_poc.py`, GREEN) proves the mechanism — register a
bound router method on a plain `fastmcp.FastMCP` and the `type_`→`type` alias survives, `self`
+ injected deps stay off the schema, and a typed error maps to `ToolResult(is_error=True)`.
For the real path:
  1. For each `c.routers` router, `router.bound_tools()` gives the bound verb methods; each
     carries `A2KitMeta` via a2kit's `_get_meta` (still imported — decorators die in Phase 7).
     Derive `name` (slug_leaf / `canonical_name_override`) + `expose` (via a2kit
     `_surfaces.matrix_for`/`mounted_on`) — reuse a2kit's derivation, don't reinvent.
  2. For `"mcp" in expose`: wrap with a per-tool `mcp_error_wrap` (typed-error → `ToolError(prose)`,
     chained) and register via `FunctionTool.from_function(..., name=name, meta=...)`. The
     `@audited` wrap is already a2kay-owned (not a2kit) so it rides along.
  3. Compute `plans[name] = page_tsv.build_encoding_plan(return_type)` and
     `settings[name] = ListViewSettings(...)` (from `meta.extras.list_view`).
  4. Middleware order (outermost first): a2kay `ErrorEnvelopeMiddleware` (typed error →
     `structured_content={"error": envelope}`, preserve the Phase-0 snapshot) → mcp-result-wire
     `FormatRoutingMiddleware(plans, consumer="llm")` → `ListViewMiddleware(settings)` → a2kay
     contamination-guard + principal-bridge policy middlewares.
  5. Register entity resources (`register_entity_resources`) on the FastMCP server too.
Open questions to resolve first: (a) do a2kay routers register a2kit `enricher`s (exception→AppError)
that the App pipeline runs? If so, replicate that translation in `mcp_error_wrap`. (b) the
`@audited` emitter is picked off `self.audit` — unaffected. (c) principal/leases bridge for the
`api`/spoke surface (Phase 5 territory; the MCP surface may not need it).

- [x] 3.1 `fastmcp_server_from_components(c)` (`src/a2kay/fastmcp_server.py`) builds a plain
  `fastmcp.FastMCP`, registers the router bound-verb methods as tools, and passes the
  behavior tests — WITHOUT an `a2kit.App`. **Two open questions resolved during build:**
  (a) a2kay registers **zero** a2kit exception-enrichers (`grep` clean) — its `enrichers=` is
  its OWN read-enricher pipeline that runs *inside* `EntityRouter.read`, so nothing to
  replicate in `mcp_error_wrap`; (b) a2kay verbs declare **no** DI-injected params — all deps
  are constructor-injected on `self`, so the FastMCP path needs **none** of a2kit's
  DI/dispatch (`fold_pipeline`), only its *derivation* helper `_build_descriptors(router, None)`
  (name/expose/return-type/encoding-plan, App-free). `tests/test_fastmcp_server.py`: frozen-
  twelve surface + create→read round-trip through an in-memory `fastmcp.Client`. `type`/`id`
  wire aliases survive via FastMCP's pydantic-`Field(alias=)` support. Full `make check` green.
- [~] 3.2 **Typed-error→`ToolResult` DONE (Invariant B).** `_error_wrap(fn)` in
  `fastmcp_server.py` catches a body-raised `AppError` and returns an `is_error`
  `ToolResult` with prose in `content` + `{"error": AppError.to_envelope_dict()}` in
  `structured_content` — the SAME envelope the App path serialized, so the frozen keys
  (`test_typed_error_renders_the_frozen_envelope`) hold byte-for-byte. `content=str(exc)`
  auto-wraps to `TextContent` (no direct `mcp.types` import; avoids a transitive-only dep).
  **Remaining:** the shelf `mcp-result-wire` format-routing (`page_tsv.build_encoding_plan`
  plans, `consumer="llm"`) + list-view projection — deferred with the shelf path-override
  (co-dev escape hatch, task 2.4); bundles naturally with Phase 4 (serve flip), where the App
  path stops being authoritative. Contamination-guard/principal not needed on the MCP surface
  (principal is spoke/`api` territory, Phase 5). **NOTE:** until format-routing lands the
  FastMCP path returns JSON `structured_content` (correct data, not yet token-lean TSV) — fine
  while serve still runs the App path.
- [x] 3.3 **DI container dropped.** `build_components()` already hand-wires every dep
  through router **constructors**; the App's `providers = ((ValidationService, …), …)`
  tuple was the last a2kit-DI surface and — since a2kay verbs declare **zero** injected
  params (3.1 finding) — a2kit's DI resolved nothing from it. Removed it from `_Kay`;
  App path stays green. New guard `tests/test_composition_root.py` (AST) asserts the
  three **lock-holding DuckDB sidecars** (`GraphStore`/`AuditStore`/`SearchStore`) are
  `.open()`-ed in exactly one place: `app.build_components` (OntologyStore excluded — a
  stateless, lockless file loader that `cli/precommit.py` legitimately builds standalone).
  Rewrote `test_validation_service_is_provided_as_singleton` →
  `..._is_shared_across_routers`: it pinned a2kit's `container().get()` singleton
  semantics (the sunset target); now it pins the REAL invariant — `entity_router._validation
  is graph_router._validation is c.validation` via constructor injection.
- [x] 3.4 Both paths coexist and both green: App path (`app_from_components`,
  DI-container-free) + FastMCP path (`fastmcp_server_from_components`). Full `make check`
  green. Phase 3 (strangle the spine) complete; the remaining format-routing polish is
  tracked under 3.2 and lands with the Phase 4 serve flip.

## 4. Flip MCP serve + keep telemetry alive

- [ ] 4.1 Test-first: port MCP e2e tests to `fastmcp.Client` in-memory; port
  `test_mcp_surface_invariant` semantics onto the FastMCP path.
- [ ] 4.2 Flip the MCP serve entrypoint to `fastmcp_server_from_components`.
- [ ] 4.3 Ship `scoped-log` (shelf, on `timefmt`) + a thin a2kay middleware that feeds it
  the tool-call fields (Invariant C); assert the telemetry snapshot still holds.
- [ ] 4.4 Give `serve_services` a FastMCP lifespan with correct shutdown order —
  watchers/triggers stop before the DuckDB handle closes (Invariant D).

## 5. Migrate the spoke to UDS (ship `uds-transport` to the shelf)

- [ ] 5.1 Freeze the `jobsdk` ctx surface behind `LoopbackCtx` (Invariant A); add the
  job version-compat check (clear message, never a raw wire error).
- [ ] 5.2 Test-first: ship `uds-transport` (shelf) — serve (bind `0700` dir / `0600` node +
  token) + connect (httpx UDS client + the FastMCP `as_proxy` factory); round-trip a call.
  (Spike already green — codify it. Rename the `X-A2kit-Token` header.)
- [ ] 5.3 Swap `jobsdk._build_loopback_ctx` off `a2kit.spoke` onto `uds-transport`;
  `serve_runs_jobs` e2e green.

## 6. Migrate the CLI

- [ ] 6.1 Test-first: port `test_cli_parity` onto the FastMCP-native CLI path
  (`fastmcp generate-cli` / a thin verb→CLI adapter over the registry).
- [ ] 6.2 Flip the CLI entrypoint; drop `a2kit.packages.cli`.

## 7. Delete the spine + evict a2kit

- [ ] 7.1 Strip the 45 `@a2kit.read/write/list_` decorators + `surfaces=`/projection
  metadata; move projection onto the inline middleware config.
- [ ] 7.2 Delete `app_from_components` / the `a2kit.App` path.
- [ ] 7.3 Remove a2kit from `pyproject.toml` + `Makefile`. Cut the `lean-wire` shelf
  tag and pin it. **Fitness function green: `grep a2kit src/a2kay` empty.**

## 8. (Own change) Local-owner bridge

- [ ] 8.1 Open `serve-local-owner-bridge` — now unblocked, its FastMCP-over-UDS spike
  already verified here. Bridge = `uds-transport` + `as_proxy` + policy. Not bundled
  with the migration.
