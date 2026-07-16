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
  a2kay's a2effect import sites: `core/typed_errors.py:18` AND `fastmcp_server.py:26` (the
  latter added in Phase 3 — the task text above was stale; **both flip together in Phase 7**,
  after the App/CLI path is gone, per the 2026-07-16 planning pass in `design.md`). The middleware
  hazard is now RESOLVED: `_error_wrap` (FastMCP path) already owns the error→ToolResult render.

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

- [x] 4.1 Test-first done via `tests/test_serve.py` (in-memory `fastmcp.Client`
  drives the real `build_serve_server`) + `tests/test_fastmcp_server.py` (the frozen-
  twelve surface, the create→read round-trip, the error envelope) + `tests/test_main_routing.py`
  (the flip predicate). The App-path `test_mcp_surface_invariant` semantics are mirrored
  on the FastMCP path by the frozen-twelve assertion in both serve tests.
  **Live-validated + hardened:** `tests/test_serve_stdio_e2e.py` launches the actual
  `python -m a2kay serve` process over a **real stdio transport** (the exact path a
  Claude Code MCP session uses) and asserts boot + frozen-twelve + write→read
  round-trip + the error envelope over the wire (~4s). Manual smoke run confirmed the
  flip boots on FastMCP 3.4.3 and that the current `content` channel is JSON (not yet
  TSV) while `structured_content` carries the full typed payload — the expected,
  policy-consistent state until format-routing lands with the committed shelf tags.
- [x] 4.2 **Flipped.** `__main__.main()` routes a plain `a2kay serve` to
  `a2kay.serve.serve` (→ `build_serve_server` → `fastmcp_server_from_components`), a
  plain `fastmcp.FastMCP` with no `a2kit.App`. Two invocations still fall through to
  the a2kit App path by design: any non-`serve` command (CLI is Phase 6) and
  `serve --internal-uds` (the spoke's UDS transport is Phase 5). `main()` no longer
  builds the App before serve-routing (that would double-open the sidecars →
  self-conflict); `OwnerConflictError` still refuses cleanly on stderr.
  **Deferred — token-lean TSV (format-routing):** the FastMCP serve returns correct
  JSON `structured_content` but not yet the shelf `mcp-result-wire` TSV `content`.
  This is a hard-sequencing constraint, not an oversight: `FormatRoutingMiddleware`
  imports the shelf `page_tsv`/`mcp_result_wire`, which are consumed via the
  **uncommitted** path override (task 2.4) — committing code that imports them would
  break `make check` on a clean checkout (the DoD). So TSV parity lands when the shelf
  packages become a committed dependency (tag cut, Phase 7), or earlier if we cut the
  wire-package tags ahead of schedule. Soft, reversible token-cost only (data identical);
  many MCP hosts read `structured_content` regardless.
- [ ] 4.3 Ship `scoped-log` (shelf, on `timefmt`) + a thin a2kay middleware that feeds it
  the tool-call fields; assert the telemetry snapshot still holds. **Additive** — the
  Phase-0 Invariant C snapshot (`test_result_label_ok_warn_error`) only pins a2kay's
  own `_result_label`, which lives inside the `@audited` method decorator and rides the
  bound verb onto the FastMCP path automatically, so the audit rows already survive the
  flip. `scoped-log` is a2kit's *structured-logging* replacement (observability), not a
  preservation invariant — and it too imports a shelf package, so it lands with the
  committed-shelf-dependency step (Phase 7).
- [x] 4.4 `serve_services` run under a FastMCP `lifespan` (`a2kay.serve.build_serve_server`)
  with the correct shutdown order (Invariant D): the two services (job-trigger, then
  fs-watcher) are cancelled + drained BEFORE the graph/audit/search DuckDB handles close,
  in that order. Pinned by `test_serve.py::test_lifespan_stops_services_before_closing_stores`
  (probe services record cancellation; store `.close` spies record order →
  `[service-stopped, service-stopped, close-graph, close-audit, close-search]`).

## 5. Migrate the spoke to UDS (ship `uds-transport` to the shelf)

- [x] 5.1 `jobsdk` ctx surface stays frozen behind `LoopbackCtx` (Invariant A — the
  transport swap is invisible; `test_preservation_surfaces` unchanged). Added the version
  handshake in `spoke_client.check_version` (pure, unit-tested): the internal server advertises
  a2kay's version via FastMCP `serverInfo` (found+fixed a bug where it advertised **FastMCP's**
  3.4.3 without an explicit `version=`), and the loopback client refuses a major-incompatible
  serve with a clear message — never a raw MCP/httpx error. Same-process (Phase 5) it is a
  no-op; it earns its keep under the Phase-8 bridge (a job reaching an older owner).
- [x] 5.2 Built `uds-transport` as a **shelf-shaped in-repo module** (`src/a2kay/uds_transport.py`,
  zero a2kay-domain imports, own `UdsTransportError`) — decoupled from the wire packages' a2kit.App
  coupling, so it lands committed now and **extracts verbatim to the shelf in the Phase-7 tag-cut
  batch** (avoids a mid-migration publish; keeps Phase 5 a clean green step). Serve side BUILT
  (bind `0700` dir / `0600` node + stale-reclaim + umask, `uvicorn` on `sockets=[sock]`); connect
  side ADOPTS FastMCP (`StreamableHttpTransport` + a `**kwargs` httpx-UDS factory). Lease-token
  auth is a2kay policy (`spoke_auth.LeaseTokenMiddleware`, header renamed `X-A2kit-Token` →
  `X-A2kay-Token`). `as_proxy` is NOT needed for the spoke (jobs are clients, not re-exposers) —
  it's a Phase-8 concern. Spike (`scratchpad/uds_wire_spike.py`) nailed 3 wire facts first: the
  MCP wire **requires** the `type`/`id` aliases (Python `type_`/`id_` rejected → the adapter maps
  them); `call_tool` success → `.data`/`.structured_content`, error → raises `ToolError` (use
  `raise_on_error=False`); a client header reaches an ASGI middleware. Tests:
  `test_uds_transport` (4), `test_spoke_auth` (4).
- [x] 5.3 Swapped `jobsdk._build_loopback_ctx` off `a2kit.spoke` onto `UdsSpokeClient` (sync-over-
  async facade: maps `type_`/`id_`→alias, decodes model→`structured_content` / list→`data`, wraps
  typed errors as `JobSpokeError`). serve.py co-resides the internal `api`-surface FastMCP over the
  UDS in the lifespan (torn down before stores close — Invariant D); `serve --internal-uds` now
  routes to the FastMCP path (`__main__`). **`a2kit.spoke` fully severed from code.** Re-homed **9**
  spoke e2e rigs (recon found 4; 5 more surfaced under `make check`: scheduler/intro-regen/
  profile-regen/projection/reactive-reconcile) onto `serve_over_uds` + `spoke_app` via a shared
  `tests/_spoke_rig.py` + `short_sock_dir` fixture (macOS 104-byte sun_path cap). Full `make check`
  green (978 passed). **Deferred to Phase 7 tag-cut:** extract the module to `packages/uds-transport`,
  cut its tag, flip the import `a2kay.uds_transport` → `uds_transport`.

## 6. Migrate the CLI

> Refined by the 2026-07-16 planning pass (`design.md` → "Phase 6-7 execution plan"). The 3-axis
> audit found the native CLI is medium/bounded: derivation is ~15 lines, error-envelope + wire
> format already exist (`_error_wrap` + shelf `page-tsv`), and `migrate.py` is the argparse
> template. The one real build is pydantic-`Field`→CLI-flag arg-parsing.

- [x] 6a.1 **Native verb derivation.** `src/a2kay/verb_derivation.py` — a 3-field `VerbDescriptor`
  (`name`/`expose`/`fn`) + `derive_descriptors(router)` reproducing the only three fields the native
  path reads — `name` (`override or f"{slug}_{leaf}"`, leaf = method name so `list_`→`entity_list_`),
  `expose` (`extras.expose` ∖ `cli`, provably == a2kit's `desc.expose`), bound `fn` (`getattr(router,
  leaf)`) — over each router's `tools` tuple. `fastmcp_server._descriptors_for` repointed off
  `a2kit._build_descriptors`; the **only** remaining a2kit read is `_marker_fields` (`_a2kit`
  `canonical_name_override` + `extras.expose`), the single seam Phase 7 repoints to the a2kay marker.
  Test-first: `tests/test_verb_derivation.py` pins a durable 45-verb golden (name→expose) **and**
  byte-for-byte equivalence to `_build_descriptors` (name + expose + same bound method) — the latter a
  migration parity guard deleted with a2kit in Phase 7. `make check` green (993 passed).
- [x] 6b.1 Re-spec'd `test_cli_parity` over a2kay's **own** registry
  (`verb_derivation.derive_descriptors`, no `app.tools()` / `a2kit.runtime.build` /
  `compose_default_surfaces`): every expected verb present under its canonical name; admin
  CLI-only (`expose==()`) except `sync`; `reconcile` CLI-only; frozen data verbs on `mcp`;
  canonical-name global uniqueness enforced natively (the `_assert_unique_canonical_names`
  backstop); typed-error `kind`→exit-code preserved. a2kit-free (7 passed). `migration/test_cli.py`'s
  `main(argv)->int` shape is the argparse template for 6b.2.
- [x] 6b.2 Native argparse CLI (`src/a2kay/cli/verbs.py`, `main(argv)->int`): two-level
  `a2kay <slug> <leaf>` over `build_components()`, verb enumeration via
  `verb_derivation.derive_cli_verbs` (leaf = `override or method-name`), flags off the pydantic-`Field`
  signature resolved through `get_type_hints(..., include_extras=True)` — **honors `Field(alias=)` →
  `--type`/`--id`** (deliberate divergence from a2kit's `--type-`; a2kit-style flags now rejected),
  `bool`→`BooleanOptionalAction` paired flag, containers/`BaseModel`→one JSON-string flag; `asyncio.run`
  the bound method; typed `AppError`→`kind` exit code (input 2 / policy·auth 77 / infra 75 / bug 70,
  `cli_exit_code` override wins) with labeled prose on stderr; argparse usage errors exit 2.
  **Output = native compact JSON** (the token-lean `page-tsv`/TSV type-routing is a shelf dep on the
  uncommitted path override — task 2.4 — so it lands with the Phase-7 tag-cut, same deferral as the
  Phase-4 serve flip; `--json` pins JSON forward-compatibly). `schema`/`list-tools` introspection
  dropped for v1. a2kit-free by construction (marker read isolated in `derive_cli_verbs`; `AppError`
  from standalone `a2effect`). Test-first: `tests/test_cli_verbs.py` (9 — round-trip, alias divergence,
  kind exit codes, argparse errors, flag machinery).
- [x] 6c.1 **Flipped `__main__` off `a2kit.run(app)`.** The non-serve/token/status fallthrough now
  dispatches to `a2kay.cli.verbs.main(argv)`; the `import a2kit` + `build_app` import are gone from
  `__main__`. Owner-conflict boot refusal re-homed into the verb CLI's `build_components` catch (clean
  stderr + exit 1, same contract as serve — never `-32000`); `tests/test_owner_conflict_boot.py`
  repointed at `verbs.build_components`. **`a2kit.run`/`a2kit.App` no longer executed by any a2kay path**
  (App path `app_from_components` still *defined* in `app.py` — deleted in 7.2). `make check` green
  (1002 passed). **Phase 6 complete.** Remaining a2kit importers = the 8 Phase-7 files: `app.py` (App
  path + `A2kitConfig`/`TokenAuth`), `core/leases.py` (`Principal`), and the 6 routers (`@a2kit.*`
  decorators + `Page` from `a2kit.packages.formatter.response`).

## 7. Delete the spine + evict a2kit

> Ordered by the 2026-07-16 planning pass. The 45-decorator swap is mechanical once 6a's native
> derivation reads a2kay's own marker. The a2effect import flip (constraint 2) is safe here because
> Phase 6 removed the a2kit App/CLI dispatch — nothing does `isinstance(exc, a2kit-repo AppError)`.

> **Sequencing correction (found in execution):** 7.1 and 7.2 are ONE atomic step — the a2kit
> App reads a2kit markers, so it cannot coexist with a2kay's own markers. Swapping the decorators
> breaks the App path immediately; both must land together (commit `2887e92`). The a2effect flip
> was likewise safe once the App path was gone (constraint 2 satisfied).

- [x] 7.1 + 7.2 **a2kay verb framework replaces a2kit; App path deleted** (commit `2887e92`).
  New `routers/_base.py`: inert `Router` MRO-anchor (a2kit's tool-collection/`bound_tools`/
  `router_slug`-stamp/enrichers/providers were all dead for a2kay — it composes on FastMCP) +
  `@read/@write/@list_` markers stamping `VerbMarker(kind, canonical_name_override, expose)`,
  returning the fn unchanged (so `@audited`/`@serialized_write` + `functools.wraps` are
  undisturbed). Swapped all 45 decorators + 6 `a2kit.Router` bases → `verb.*`; repointed
  `_marker_fields` off `_a2kit` onto `VERB_MARKER_ATTR`. Deleted `build_app`/`app_from_components`/
  `_Kay(a2kit.App)` + the a2kit imports (`import a2kit`/`A2kitConfig`/`TokenAuth`) from `app.py`;
  `__init__` exports `build_components`. Repointed 13 App-path test files onto `build_components`/
  `derive_descriptors`/serve helpers; `test_mcp_surface` reads the a2kay marker. Dropped the obsolete
  a2kit-equivalence parity test (durable golden carries it now). Decision on `list_` `list[T]`-return
  check: **dropped** (a2kay never trips it; the marker records `kind` for legibility only).
  `make check` green (1000 passed).
- [x] 7.1b Re-home + config rename + residue. `Principal` re-homed → a2kay frozen dataclass in
  `leases.py` (commit `8e8ae9b`). **Config rename + migration** (commit `8e9cb4d`, user decision
  "rename everything + migrate"): `A2KIT_CONFIG_HOME`→`A2KAY_CONFIG_HOME` (bare base; layout's
  `/a2kay/<instance>/` segment unchanged), `A2KIT_MCP__INSTRUCTIONS`→`A2KAY_MCP_INSTRUCTIONS`, and a
  guarded one-time `migrate_legacy_config` that moves `<old a2kit home>/a2kay`→`<new home>/a2kay`
  (audit history is not regenerable). **Residue sweep** (commit `3c5fee7`): ~29 files' a2kit
  doc-comments rephrased to a2kay's own mechanisms; pyproject/Makefile cleaned. The a2effect import
  flip needed NO code change (`from a2effect import` is package-named, not `a2kit`); it became correct
  once a2effect was declared as a direct shelf dep (7.3).
- [x] 7.3 **a2kit dependency removed** (commit `67cf801`). Dropped `a2kit>=0.45.0` + the `../a2kit`
  path source from pyproject; added `a2effect` + `page-tsv` (direct) and `lean-wire` (transitive)
  git+tag shelf sources; flipped the 3 router `Page` imports off `a2kit.packages.formatter.response`
  onto `page-tsv` (verbatim-promotion `Page`, drop-in). `uv.lock` has zero a2kit entries.
  **Scope corrections (found in execution):** `scoped-log` was never built (telemetry deferral,
  nothing to tag); `uds_transport.py` was deleted in Phase 5's later loopback-TCP migration
  (`net_transport.py` superseded it) — nothing to extract. `mcp-result-wire` tagged on the shelf but
  NOT adopted (a2kay's FastMCP path still returns JSON; the token-lean TSV format-routing remains the
  Phase-4/6 deferral, a separate future enhancement). **Fitness function GREEN:** `grep -ri a2kit
  src/a2kay` returns only the 6-line `legacy_config_root`/`migrate_legacy_config` migration shim (the
  one permitted transitional reference — it must name the old home; deletable in a later release once
  users have booted once). make check green (1004 passed).

**PHASE 7 COMPLETE — a2kit is fully evicted:** no imports, no dependency (uv.lock/pyproject/Makefile
clean), no residue beyond the migration shim. Shelf side: a2effect promoted + tagged `a2effect-v0.1.0`;
wire family tagged `lean-wire`/`page-tsv`/`mcp-result-wire`-v0.1.0; all pushed on `work/a2kay`.
Remaining shelf hygiene (NOT blocking a2kay, which consumes the tags): land `work/a2kay` on the shelf's
`main` (repo-specific `make catalog` + ledger row + `git worktree remove`).

## 8. (Own change) Local-owner bridge

- [ ] 8.1 Open `serve-local-owner-bridge` — now unblocked, its FastMCP-over-UDS spike
  already verified here. Bridge = `uds-transport` + `as_proxy` + policy. Not bundled
  with the migration.
