## Why

a2kay is built **on** `a2kit`, a framework whose one public type — `a2kit.App`
(the god-object composition root) — owns a2kay's DI container, config, dispatch
pipeline, surfaces, transports, and serve loop. a2kit is being sunset: FastMCP
3.x now ships natively the features a2kit was built to add (code-mode/Monty
sandbox, multi-transport, tool-failure `ToolResult`, `generate-cli`), so the
framework is now overlap and maintenance treadmill (a2kit ADR 0032). Two
consequences force this program:

- **The corpse is load-bearing in a2kay's Definition of Done.** `make check`
  runs `a2kit lint static/rego/runtime --import a2kay.app:build_app`, and
  `build_app` returns an `a2kit.App`. a2kay cannot let a2kit rot while depending
  on it — every a2kit change ripples in through an editable path dependency.
- **The multi-session bridge is blocked on it.** `serve-local-owner-bridge`
  (parked) needs the UDS serve/consume substrate re-homed composably; today that
  substrate is borrowed from a2kit `serve.py` + `SpokeClient`.

The decided direction (see the AskUserQuestion thread and AGENTS.md §3): a2kay
**owns nothing of a2kit by the end**; genuinely-reusable, substrate-indifferent
**substantial parts promote to the shelf** (a2kay becomes a thin composition layer over
shelf packages); only a2kay's own domain, policy, and ~120 lines of wiring stay in a2kay;
everything FastMCP now owns is **deleted**. a2kay is the driving pilot — a2web and
mcp-gateway migrate later, out of scope. The shelf packages are **pre-1.0**: a2kay shapes
them, a2web validates them (see the maximize-shelf principle in `design.md`).

## What Changes

The fitness function is one line: **`grep -r a2kit src/a2kay` returns nothing**,
and `make check` is green **at every step** of getting there.

- **Compose a2kay on plain `fastmcp.FastMCP` directly.** Retire `a2kit.App`;
  `build_components()` (already spine-free) stays the single composition root and
  gains a `fastmcp_server_from_components()` beside `app_from_components()`. Both
  paths run green in parallel (strangler) until the App path is deleted last.
- **Promote the wire-format family to the shelf** as two interconnected packages:
  **`lean-wire`** (the TSV codec + `PruneEmpty`, **newline bug fixed**, golden-bytes tests
  inside) and **`page-tsv`** on top (`Page` + format inference + the consumer-aware render).
  The consumer-conditional logic stays clean because the `consumer` (`llm`/`code`/`machine`)
  is a **parameter** a2kay passes in — the whole wire format lives in one shelf owner, so it
  cannot drift.
- **Promote the generic MCP result middleware to the shelf** (`mcp-result-wire`:
  format-routing + field-projection, on `page-tsv`). Only a2kay's *policy* middlewares stay
  thin in a2kay: the contamination guard, the principal→leases bridge, and error→`ToolResult`.
- **Promote logging to one shelf package** (`scoped-log`): the structured async emitter +
  the condensed-line / ambient-scope / `elapsed_ms` telemetry, with MCP-specific fields
  parameterized (the "better than raw `structlog`" house wire-style is the shelf's point).
- **Promote the UDS substrate to the shelf** (`uds-transport`: serve + connect, with the
  `0700`/`0600` + token security defaults baked in — simple, secure, isolated). The
  MCP-over-UDS client is ~4 lines of FastMCP glue — a live spike proves it end-to-end. This
  is exactly what `serve-local-owner-bridge` needs.
- **Promote `a2effect` off a2kit** — a2kay's `AppError` base lives *inside the a2kit
  repo*, so "zero a2kit" requires it to move to the shelf too (its own sequenced change).
- **Reuse the shelf instead of a2kit** for config (`settings-base` + a2kay's own
  `BaseSettings`), atomic writes (`atomic-io`), DuckDB open (`duckdb-sidecar`),
  and elapsed-time formatting (`timefmt`).
- **Drop the DI container — the one concern that is a *pattern*, not a package.** Hand-wire
  in `build_components()` (it already does, in ~120 lines). The strangler POC proves this is
  FastMCP-native with zero hacks; a DI *package* would betray the philosophy. This is the
  "small and simple" that correctly stays in a2kay.
- **Delete what FastMCP 3.x owns:** code-mode, transports/serve multiplex,
  tool-failure wrapping, MCP server assembly, `generate-cli`, in-memory test
  client. Consumer talks to FastMCP directly.

Sequenced as phases (see `design.md` + `tasks.md`), each its own green step:
**freeze a2kit → retire the lint DoD → ship the wire packages (`lean-wire`/`page-tsv`/
`mcp-result-wire`) → strangle the spine → flip serve (+ `scoped-log`) → migrate spoke
(→ `uds-transport`) → migrate CLI → strip decorators + delete App.** `a2effect` promotes
on its own track (prerequisite for true zero-a2kit).
The local-owner **bridge is Phase 8, its own change** (`serve-local-owner-bridge`) —
new capability with real concurrency hazards, never bundled with the migration.

## Capabilities

### New Capabilities

- `fastmcp-native-composition`: a2kay composes directly on FastMCP with zero
  a2kit dependency; every substantial substrate concern promotes to the shelf and
  a2kay keeps only its domain, policy, and wiring; and the migration preserves four
  load-bearing surfaces that plain FastMCP would silently drop (the `jobsdk` public
  contract, error-envelope shapes, tool-call telemetry, and `serve_services` lifecycle order).

## Impact

- **Code:** touches a2kay's composition root (`app.py`), all 6 routers (45 verb
  decorators + 37 `surfaces=` annotations), `jobsdk.py` (spoke client), the serve
  entrypoint, the CLI, and **23 test files** that import a2kit (a workstream in
  its own right — `test_cli_parity` and `test_mcp_surface_invariant` are tests
  *of* a2kit semantics and get re-specified, not ported).
- **Definition of Done:** `make check`'s `a2lint` target (three `a2kit lint`
  invocations) is replaced by ruff + import-linter equivalents in Phase 1, before
  the spine moves; a2kit leaves `pyproject.toml` and the `Makefile` in Phase 7.
- **Shelf:** adds **`lean-wire`**, **`page-tsv`**, **`mcp-result-wire`**, **`scoped-log`**,
  **`uds-transport`**, and requires promoting **`a2effect`** off a2kit; reuses
  `settings-base`/`atomic-io`/`duckdb-sidecar`/`timefmt`. All new packages are **pre-1.0**,
  co-developed via the path override; cut tags at the **end** of the spine swap once a2web
  can validate the shapes.
- **a2web is not migrated here, but must not silently break.** Dropping the DI container
  + `a2kit.testing` orphans a2web (its src + 105 test refs lean on both). **Decision:
  a2kit stays in maintenance for a2web until a2web migrates** (its own later program).
- **Unblocks:** `serve-local-owner-bridge` (Phase 8) — its one load-bearing
  adopt (FastMCP-over-UDS + `as_proxy`) is already spike-verified here, and its transport
  is now the `uds-transport` shelf package.
- **Follow-on (out of scope):** a2web and mcp-gateway migrations onto these shelf packages;
  promoting `auth` ASGI and the `lint` engine when they're reached.
- **a2kit (separate repo):** its `refound-a2kit-as-fastmcp-helpers` proposal is
  reframed — the surviving substrate's home is **the shelf** (promotion), not
  FastMCP upstream, and a2kay is the pilot that proves the shapes.
