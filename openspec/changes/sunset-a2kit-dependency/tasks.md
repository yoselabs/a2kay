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
- [ ] 2.3 Ship `mcp-result-wire` (shelf, on `page-tsv`): the generic FastMCP middleware.
  **Deferred into Phase 3** — it wraps FastMCP's `Middleware.on_call_tool` and drives
  `render_plain`/`encode_page_tsv_dict`, so it is authored while building the FastMCP path
  (task 3.2) rather than standalone. Needs a2kit's `packages/mcp` middleware source read first.
- [~] 2.4 Consume the shelf packages from all NEW code. Leave existing router imports on
  a2kit's formatter — repoint is coupled to the spine swap (Phase 3). All packages pre-1.0,
  co-developed via an **uncommitted** path override (shelf ESCAPE-HATCH); tags cut at end
  of Phase 7. (lean-wire + page-tsv live on the `work/a2kay` shelf worktree, unmerged.)

## 2a. Promote `a2effect` off a2kit (prerequisite for zero-a2kit; own change)

- [ ] 2a.1 Promote `a2effect` (a2kay's `AppError` base) to the shelf. Decide its boundary:
  does the raises-lint ride along or split; is `translate.py` package or doctrine. Repoint
  a2kay's `from a2effect import …` at the shelf package. (Coordinate with the deferred rego
  lint engine — two lint engines, one decision.)

## 3. Strangle the spine — FastMCP path beside the App path

- [ ] 3.1 Test-first: a `fastmcp_server_from_components(c)` builds a plain
  `fastmcp.FastMCP`, registers tools calling the same router methods, and passes the
  existing tool-behavior tests — WITHOUT constructing an `a2kit.App`.
- [ ] 3.2 Wire the shelf `mcp-result-wire` middleware (format-routing over `page-tsv` +
  field-projection) and a2kay's KEEP-THIN policy middlewares (contamination guard, principal
  bridge, typed-error→`ToolResult` — preserve envelope shapes, Invariant B).
- [ ] 3.3 Drop the DI container: hand-wire in `build_components()`; add a test that
  `build_components` is the ONLY composition root (nothing else constructs a store).
- [ ] 3.4 Both paths coexist and both are green (App path + FastMCP path).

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
