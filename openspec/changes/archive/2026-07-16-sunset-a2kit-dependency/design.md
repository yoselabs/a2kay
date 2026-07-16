# Design — sunset a2kay's a2kit dependency

This is the decomposition (what leaves and where it goes), the hierarchy (how the
pieces stack), the safe strangler order (how a2kay stays green throughout), and
the four preservation invariants (surfaces plain FastMCP would silently drop).

Grounded in: a full census of a2kit's 155 modules, a shelf reuse audit, a
UDS-substrate deep-dive, a **live spike** (FastMCP-over-UDS + `as_proxy`, green),
and a Fable pressure-test that corrected the scope and two verdicts. Verdict
vocabulary, re-weighted by the house principle below:
DELETE · SHELF · REUSE-SHELF · KEEP-THIN (small+simple, in a2kay) · DROP.

## Governing principle: maximize the shelf, keep a2kay thin

The house rule for this program (owner's call, and sound for this ecosystem):
**offload as much as possible to the shelf; a2kay becomes a thin composition layer over
shelf packages.** If a concern is substantial and must move off a2kit, it moves to the
**shelf** — never "inline into a2kay." Only the **small and simple** — a2kay's own domain,
its policy, and its ~120 lines of hand-wiring — stays in a2kay. The shelf is the
better-than-ecosystem "standard library" that makes a2kay (and later a2web and others)
read clean and pattern-driven.

This deliberately overrides the usual "don't extract before a 2nd consumer" caution, and
that override is justified *here*: across **one owner's own ecosystem** (a2kay, a2web,
mcp-gateway, …) a second consumer is **near-certain**, so the doctrine's real risk —
guessing wrong about whether something is reusable — mostly evaporates. The residual real
cost is **API churn**: a2kay (the pilot) shapes each package first, and a2web may reshape
it on migration. Mitigation, and the honest price: keep these packages **pre-1.0**,
co-develop via the path override, expect to reshape, and stabilize a tag only once a2web
has validated the API.

## The trisection — every a2kit part a2kay touches

a2kit cleaves three ways; under the principle above, "substantial" resolves to the shelf:

| a2kit part | verdict | where it goes |
|---|---|---|
| `App`, runtime, verbs, routers, dispatch pipeline, surfaces, `context` var, DI-coupled glue | DELETE (spine) | a2kay composes on plain FastMCP |
| code-mode/Monty, transports+`serve` multiplex, tool-failure wrapping, `mcp/server` assembly, `generate-cli`, in-mem test client | DELETE (FastMCP owns) | FastMCP 3.x native |
| `config` object (`A2kitConfig`) | DELETE | a2kay `BaseSettings` + **REUSE `settings-base`** |
| `formatter/` codec (TSV + `PruneEmpty`) | **SHELF** | leaf pkg **`lean-wire`** — newline bug fixed, golden-bytes tests inside |
| `formatter/` `Page` + `page` + `inference` + `render` (consumer-aware format) | **SHELF** | pkg **`page-tsv`** on `lean-wire`; the `consumer` is a **parameter** (whole family in one package → no split, no drift) |
| `formatter` MCP result routing + field-projection/pagination (generic agent-result shaping) | **SHELF** | a FastMCP-middleware pkg pairing with `page-tsv` |
| contamination guard · principal bridge · error→`ToolResult` | **KEEP-THIN** | a2kay policy (its leases, its own taxonomy) — small, stays in a2kay |
| `spoke.py` + UDS bind/serve/connect | **SHELF** | pkg **`uds-transport`** (serve + connect; `0700`/`0600` + token built in; simple, secure, isolated) |
| `log/` (facade + LDD/condensed/scope/elapsed telemetry) | **SHELF** | ONE pkg **`scoped-log`** — MCP-specific fields parameterized; leans on `timefmt` |
| **`a2effect`** (a2kay's `AppError` base; lives *inside a2kit*) | **SHELF** | promote off a2kit (own change) or "zero a2kit" is false |
| DI container (`packages/di/`) | **DROP → KEEP-THIN** | hand-wire in `build_components()` — the one concern that is a *pattern*, not a package |
| atomic write · DuckDB open · elapsed-ms | REUSE-SHELF | `atomic-io` · `duckdb-sidecar` · `timefmt` |
| `auth/` ASGI · `lint/` engine · `connections/` store | SHELF-LATER | out of scope here; promote as a2kay/a2web reach them |

**Boundary design (Fable-councilled + the maximize-shelf principle):**

- **The whole format family goes to the shelf — `lean-wire` + `page-tsv`, interconnected.**
  `lean-wire` is the codec leaf (TSV encode + `PruneEmpty`; `pydantic`+stdlib). `page-tsv`
  sits on it and holds `Page`, the annotate-return-type→format inference, and the
  consumer-aware render. **How the consumer-conditional logic stays clean (the owner's
  worry):** `render` is pure compute whose `consumer` (`llm`/`code`/`machine`) is a
  **parameter** — `render(value, *, consumer, plan)`. a2kay decides `consumer` once at
  server-build time (llm normally, code under code-mode) and passes it in; the package never
  sniffs who's calling. Because the ENTIRE wire format (codec + envelope + render) lives in
  **one shelf owner**, there is no split, and Fable's "two implementations drift" hazard
  cannot arise — it is designed out by keeping it whole *in the shelf*, not by keeping it in a2kay.
- **Naming.** `lean-wire` (codec) + `page-tsv` (the format on top) — both fit the shelf
  grammar (`json-in-html`/`timefmt`); the dropped `a2format` failed it (product-branded,
  a genre not a capability). All names here are pre-1.0 and may change.
- **The codec has a newline bug — fix before promotion (bug rides along).** `tsv.py` uses
  `QUOTE_MINIMAL` with no cell sanitization and `page.py` invites "split on `\n`": a field
  containing `\n`/`\t` yields a quoted cell with an embedded newline → an LLM reading
  line-oriented silently misattributes rows. Escape `\n`/`\t` (line-honest); ship
  golden-bytes tests **inside** `lean-wire`. Wire-format version = the package **semver**.
- **The generic MCP result middleware goes to the shelf too**, pairing with `page-tsv`
  (format-routing that drives the render + field-projection/pagination). Only the
  a2kay-specific policy stays **KEEP-THIN** in a2kay: the contamination guard, the principal
  bridge (wired to a2kay's leases), and the error→`ToolResult` mapping (a2kay owns its taxonomy).
- **Logging → ONE shelf package `scoped-log`** (not split, not deferred). It carries the
  structured async emitter facade AND the condensed-line / ambient-scope / `elapsed_ms`
  telemetry — the "better than raw `structlog`" house wire-style is exactly the shelf's
  reason to exist. Kept substrate-indifferent by **parameterizing the MCP-specific fields**
  (tool/surface/principal are values the caller passes, not columns the package knows); the
  `fastmcp` sniff is excised. Leans on `timefmt`. (Adopt `structlog` *underneath* only if it
  earns its weight — the value is the house format, not the plumbing.)
- **DI → no package; the pattern IS the answer, and it is already FastMCP-native.** The
  strangler POC proved a2kay's verbs register on plain FastMCP with **zero hacks**: deps are
  constructor-injected on the router instance, verbs take no `ctx`/DI params (verified across
  every router), FastMCP sees plain functions. So there is nothing to "make native" and
  nothing to shelf — a DI *container* would betray the very philosophy that is working. The
  ~120-line `build_components()` hand-wiring is the "small and simple" that correctly stays
  in a2kay; discipline: it is the **only** composition root (enforced by test).
- **UDS → shelf as `uds-transport`** (serve + connect in one package; socket-security
  defaults `0700` dir / `0600` node / token baked in — simple, secure, isolated). The future
  bridge's singleton-election core rides on top (Phase 8). Rename the `X-A2kit-Token` header
  so a live protocol doesn't carry the dead framework's name.
- **`a2effect` → shelf (prerequisite).** a2kay's `AppError` base lives *inside a2kit*, so
  "zero a2kit" requires promoting it (own change; decide the raises-lint's fate + whether
  `translate.py` is package or doctrine — coordinate with the rego lint engine).
- **`is_basemodel`** rides along into `page-tsv` (a rule-of-three primitive; ledger it).

**Out of THIS program, but named now (not discovered later):** dropping the DI container +
`a2kit.testing` **orphans a2web** — its src leans on `Lazy`/`runtime.build`/`serve_process`/
`config.A`, its tests on `a2kit.testing` (105 refs: `lazy` ×20, `ambient_for_tests` ×33,
`make_client` ×7). Decision required and recorded in the proposal: **a2kit stays in
maintenance for a2web until a2web migrates** (its own later program). This program is
a2kay-driven; it does not migrate a2web, but it must not silently break it.

## The hierarchy (bottom-up in dependency)

The result under the maximize-shelf principle: **a2kay is a thin shell** — compose on
FastMCP, wire components, hold domain + policy — over a **rich shelf** that carries every
substantial substrate concern. a2kay's own footprint shrinks to its verbs, its stores,
`build_components()`, and a few policy middlewares.

```
T3  a2kay (thin shell)  ──composes on──▶  fastmcp.FastMCP        [ADOPT — replaces a2kit.App]
     │  keeps: verbs · stores · build_components() wiring · KEEP-THIN policy
     │         (contamination guard · principal→leases bridge · error→ToolResult)
     │
     ├─ SHELF — new packages (pre-1.0; a2kay pilots, a2web validates)
     │    page-tsv        Page + inference + consumer-aware render   ──▶ lean-wire
     │    lean-wire       TSV codec + PruneEmpty  (newline fixed; golden-bytes tests inside)  ── leaf
     │    mcp-result-wire generic FastMCP middleware: format-routing + field-projection  ──▶ page-tsv
     │    scoped-log      structured async log + condensed/scope/elapsed telemetry  ──▶ timefmt
     │    uds-transport   UDS serve + connect (0700/0600 + token; simple·secure·isolated)
     │    a2effect        AppError base + envelope   (must leave a2kit for "zero a2kit")
     │
     ├─ SHELF — reuse existing, zero new code
     │    settings-base · atomic-io · duckdb-sidecar · timefmt
     │
     └─ DROP:  DI container → hand-wire in build_components()   [a pattern, not a package]

Phase 8 (own change, serve-local-owner-bridge):
     local-owner-bridge  =  uds-transport  +  fastmcp.as_proxy  +  singleton-election core + policy
                             (idle-shutdown · version handshake · DuckDB-open-on-acquire)
```

Intra-shelf edges: `page-tsv → lean-wire`, `mcp-result-wire → page-tsv`, `scoped-log →
timefmt`. This is a real (shallow) hierarchy — accepted deliberately under the maximize-shelf
principle, not the leaf-only default. a2kay imports these packages; it contains almost none
of their code.

### The UDS "shared contract" question — resolved

No `uds-common` package. Within `uds-transport`, the serve side (the owner) and the
connect side (every attaching session) share only the **socket path** — and a2kay owns
it, because only a2kay knows about vaults and the macOS 104-byte `sun_path` limit.
The bridge computes one `Path` and hands it to both; that single source **is** the
contract, and it needs no package. A shared package holding a `Path` alias + a mode
constant is a shallow, negative-value boundary. The **real** cross-process contract
Fable named is not framing/path — it is the `jobsdk` ctx surface (auth token +
tool/arg/error schema stability), whose owner is `jobsdk`, addressed by Invariant A
below, not by a transport package.

## The spikes (load-bearing swings — both GREEN)

### Spike 2 — the strangler seam (a real verb on plain FastMCP)

`scratchpad/strangler_poc.py`, against `fastmcp 3.4.3`. Reimplements the `lean-wire`
codec + the page-tsv family (`encode_tsv`, `Page`, envelope assembly) **independently**
(no a2kit import) and registers a real `graph.query`-shaped verb (`Page[EntitySummary]`,
`type` alias, deps constructor-injected on a router object — no DI container) on a plain
`fastmcp.FastMCP`. Result:

- **schema:** the `type` alias (`type_`→`type`) survives natively; injected deps are
  absent from the wire schema. ✅
- **success:** `content[0].text` equals a2kit's golden page-tsv bytes **byte-for-byte**
  (`{"next_cursor":null,"items":"uri\ttype\t…\n…\n","_items_format":"tsv"}`);
  `structured_content` is the plain page dict. ✅
- **error:** a typed error maps to native `ToolResult(is_error=True)` with a2kit's exact
  prose (`Input error (_NotFound): … \n\nHint: …`) and structured envelope. ✅

This validates Phase 2 (`lean-wire` + the `page-tsv` render lift clean onto plain FastMCP),
Phase 3 (the seam), the DI drop, and Invariant B in one shot — the POC reimplemented exactly
what `lean-wire` + `page-tsv` will own, and it reproduced a2kit's bytes. **Impl note (banked for Phase 3 / Invariant B):** the error
path needs a *two-piece* mechanism — a per-tool wrapper converting the typed error to
FastMCP's `ToolError(prose)` **chained** (`raise ToolError(...) from exc`), plus an
outer middleware recovering the envelope from `__cause__`. A single catch-all
middleware does **not** work: FastMCP masks plain exceptions into a generic error
result *before* middleware sees them. This is exactly a2kit's `McpErrorRenderStage` +
`TypedErrorEnvelopeMiddleware` split — reproduce both, not one.

### Spike 1 — FastMCP over a Unix socket + cross-process proxy (bridge substrate)

`scratchpad/uds_bridge_spike.py`, run against a2kay's `fastmcp 3.4.3`:

1. `FastMCP.http_app(path="/mcp/", host_origin_protection=False)` served over a
   `0600 AF_UNIX` socket via `uvicorn.Server(...).serve(sockets=[sock])`.
2. A `fastmcp.Client(StreamableHttpTransport(url, httpx_client_factory=…uds…))`
   — the factory a ~4-line `httpx.AsyncClient(transport=AsyncHTTPTransport(uds=path))`
   accepting `**kwargs` — lists tools and calls one over the socket. ✅
3. `FastMCP.as_proxy(uds_client)` wraps it; a client onto the proxy fans the same
   call through cross-process. ✅

Result: **BUILD `uds_serve` (uvicorn+stdlib), ADOPT the client+proxy (FastMCP).**
No custom MCP transport. Two gotchas recorded for the impl: `host_origin_protection`
**must** be off for a synthetic-host UDS (else HTTP 421), and the factory **must**
accept `**kwargs` (FastMCP passes `follow_redirects`/`auth`/…). This retires the
first task of `serve-local-owner-bridge`.

## The safe strangler order (green at every step)

`build_components()` (app.py:81→185) already returns a plain `Components` dataclass;
**only `app_from_components()` (app.py:239, `class _Kay(a2kit.App)`) touches the
spine.** That seam is what makes this a boring migration.

0. **Freeze a2kit.** It is an editable path dep — stop co-developing it; treat it as
   a read-only vendor for the duration.
1. **Retire the lint DoD** (own change): replace the three `a2kit lint` Makefile
   targets with ruff + import-linter rules that keep the survivable intent (most
   `AK###` rules are verb-DSL rules that die with the DSL). Drop a2kit from the DoD
   path so later phases can move the spine without `make check` going red.
2. **Ship the wire shelf packages** — `lean-wire` (codec + `PruneEmpty`, newline fixed,
   golden-bytes tests inside), `page-tsv` (on it), and `mcp-result-wire` (the generic
   middleware). Build all *new* code against them, but leave existing router imports on
   a2kit's formatter (repointing `Page` while still on `a2kit.App` silently breaks page/TSV
   formatting — a2kit inspects return annotations against *its* `Page` class; the repoint and
   the spine swap are coupled and move together). Co-develop via the path override.
3. **Strangle the spine.** Add `fastmcp_server_from_components(c)` beside
   `app_from_components(c)`: register tools that call the same router methods directly,
   with the shelf `mcp-result-wire` middleware (format-routing over `page-tsv`) plus a2kay's
   KEEP-THIN policy middlewares (guard, principal bridge, error mapping) and `scoped-log`
   (Invariant C). Both paths coexist; tests pass on both. **Verified general:** no a2kay verb takes a `ctx`/`ToolContext` or
   DI-injected param — every store/service dep reaches its router by `__init__`
   constructor injection (graph.py:47, entity.py:90, admin.py:93), so registering
   bound router methods on plain FastMCP needs no DI param-injection and no ctx
   synthesis. a2kit's DI-param feature is unused by a2kay's verbs.
4. **Flip the MCP serve entrypoint** to the FastMCP path; port MCP e2e tests to
   `fastmcp.Client` in-memory. Ship the logging middleware **in this change**
   (Invariant C).
5. **Migrate the spoke.** Ship `uds-transport` (shelf) + wire the MCP-over-UDS client
   inside `jobsdk._build_loopback_ctx`; freeze the `jobsdk` ctx surface first
   (Invariant A).
6. **Migrate the CLI** (27 `surfaces=cli` verbs); port `test_cli_parity`.
7. **Strip the 45 decorators, delete the App path, remove a2kit** from
   `pyproject.toml` + `Makefile`. Fitness function green: `grep a2kit src/a2kay`
   empty.
8. **Bridge — own change** (`serve-local-owner-bridge`). New capability, real
   concurrency hazards (two sessions racing start-or-connect; idle-shutdown firing
   while a spawned job holds a lease; a SIGKILL'd owner leaving a socket that makes
   `connect` hang). Migrate 1:1 first; add capability last, so a break is a bridge
   bug, never confused with a migration bug.

## The four preservation invariants (what plain FastMCP silently drops)

- **A — `jobsdk` is a public API.** Vault jobs (`.a2kay/jobs/*.py`, third-party
  code) import the job ctx. The spoke protocol swap (a2kit `SpokeClient` →
  MCP-over-UDS) MUST be invisible behind `LoopbackCtx`. The version handshake
  belongs **here**, not the bridge: a job written against last month's a2kay runs
  after an upgrade, or fails with a clear message — never a raw wire error.
- **B — Error-envelope shapes are a designed surface.** `test_self_correcting_errors.py`
  exists because agent-facing error strings drive skill self-correction. a2kit's
  tool-failure wrapping shaped them. The typed-error→`ToolResult` mapping MUST
  preserve the shapes; snapshot-test the envelopes **before** the swap.
- **C — Telemetry must not go dark.** a2kit's `log` package emits a2kay's tool-call
  LDD; plain FastMCP emits nothing. The `scoped-log` shelf package + a thin a2kay middleware
  that feeds it the tool-call fields ship in the **same** change that flips serve (Phase 4) —
  observability is needed most during the flip.
- **D — `serve_services` lifecycle + shutdown order.** The job-trigger and fs-watcher
  services run inside a2kit's single `async with runtime:`. They need a FastMCP
  lifespan equivalent, and **watchers/triggers must stop before the single DuckDB
  handle closes**, or shutdown races the write-guard against a closed handle.

## Build-vs-adopt ledger

| Concern | Verdict | Why |
|---|---|---|
| Composition root | ADOPT `fastmcp.FastMCP` | replaces `a2kit.App`; mcp-gateway already runs this way |
| MCP-over-UDS client + fan-out | ADOPT FastMCP `httpx_client_factory` + `as_proxy` | spike-proven; ~4 lines of glue |
| UDS serve + connect | BUILD → shelf `uds-transport` | FastMCP has zero UDS; uvicorn+httpx+stdlib; security defaults baked in |
| TSV codec + `PruneEmpty` | BUILD → shelf `lean-wire` | shared wire contract; fix newline first; golden-bytes tests inside |
| `Page` / inference / consumer-aware render | BUILD → shelf `page-tsv` (on `lean-wire`) | `consumer` is a parameter; whole format in one owner → no drift |
| generic MCP result middleware (format-routing + field-projection) | BUILD → shelf `mcp-result-wire` (on `page-tsv`) | reusable across FastMCP servers; a2kay keeps only its policy middlewares |
| structured log + LDD/condensed/scope telemetry | BUILD → shelf `scoped-log` (on `timefmt`) | one package; MCP fields parameterized; house wire-style is the value |
| error base (`AppError`) | PROMOTE `a2effect` off a2kit | a2kay imports it; lives in the a2kit repo → must leave for "zero a2kit" |
| config | REUSE `settings-base` + own `BaseSettings` | shelf covers env-ref/config-path/secret-strip |
| atomic write / DuckDB open / elapsed | REUSE `atomic-io` / `duckdb-sidecar` / `timefmt` | already in a2kay's orbit |
| DI container | DROP (hand-wire) | a *pattern*, not a package; POC-proven FastMCP-native; `build_components` does it in ~120 lines |
| code-mode / transports / tool-failure / server assembly / gen-cli | DELETE | FastMCP 3.x native |

## Rejected alternatives

- **Keep the page-tsv family inline in a2kay** (the earlier, doctrine-default plan).
  Rejected under the maximize-shelf principle: it thickens a2kay for no gain when the 2nd
  consumer is near-certain across the owner's ecosystem. The one real hazard behind the old
  plan — codec-in-package vs render-in-app drifting — is **designed out** by putting the
  *whole* format (codec + render) in the shelf under one owner, with `consumer` as a parameter.
- **Split the codec from the format** (`tsv`-leaf only; render elsewhere). Rejected: that is
  exactly the two-implementations-drift trap. `lean-wire` (codec) and `page-tsv` (format) are
  a deliberate shallow hierarchy, both shelf-owned, so the wire format has one home.
- **A `uds-common` shared-contract package.** Rejected: shallow; the path is consumer-owned
  and the real cross-process contract is the `jobsdk` surface. `uds-transport` bundles serve
  + connect in one package instead.
- **A DI container (keep a2kit's, or adopt dishka/lagom), or a shelf DI package.** Rejected:
  a2kay has only process-lifetime singletons; a container is ceremony over hand-wiring it
  already does, and a DI package would betray the philosophy that's working. DI is the one
  concern that is a *pattern*, not a package — `build_components()` stays the **only**
  composition root (enforced by test).
- **Bundle the bridge into the migration.** Rejected: new capability + concurrency
  hazards; migrate 1:1 first so failures are attributable.

## Phase 6-7 execution plan (2026-07-16 planning pass)

A three-axis read-only audit (decorator/derivation · CLI runtime · types/errors/deps) mapped the
*exact* remaining a2kit coupling before writing the final-eviction code. Headline: the surface is
**concentrated and mostly trivial**, not the ~30-file scatter the fitness grep implies.

### The coupling, fully mapped

| Kind | Sites | Weight | Replacement |
| --- | --- | --- | --- |
| **CLI runtime** | `__main__.py:145` `a2kit.run(app)` — the LAST `a2kit.App` consumer | **medium (the real build)** | native argparse verb-CLI over `build_components()` |
| **Verb derivation** | `fastmcp_server.py` `_build_descriptors` (reads only `name`/`expose`/`fn`) | **~15 lines** | a2kay-owned derivation (name = `override or f"{slug}_{leaf}"`; expose = surfaces-tuple ∖ `cli`) |
| **Decorators** | 45 `@a2kit.read/write/list_` across 6 routers — stamp name + `surfaces=` | **1:1 swap** | a2kay-owned marker recording (verb-kind, surfaces, name-override) |
| **a2effect `AppError`** | `typed_errors.py:18`, `fastmcp_server.py:26` (vendored *inside* a2kit repo) | **prerequisite (Phase 2a)** | promote a2effect whole → shelf; flip both sites together |
| **`Principal`** | `leases.py:24` `from a2kit.packages.context` (4 fields) | **trivial** | a2kay-owned dataclass |
| **`$XDG/a2kit` path** | `ontology_store.py:64-65` (string literal) | **data-migration decision** | keep `a2kit/` for install compat, or rename + migrate — decide explicitly, don't rename blind |
| **Comment/docstring residue** | ~10 files (`responses.py`, `write_guard.py`, `surface.py`, …) | **zero runtime** | delete on sight; the fitness grep flags them |

### Sequencing constraints (the non-obvious ones)

1. **a2effect before the final cut.** a2kay's whole typed-error hierarchy subclasses `AppError`,
   which ships from inside a2kit. `grep a2kit src/a2kay == empty` is impossible while that base
   lives in the a2kit repo → **Phase 2a is a hard prerequisite for Phase 7**.
2. **The recursion hazard is real but time-boxed.** a2kit's App dispatch does
   `isinstance(exc, a2kit-repo AppError)`. If a2kay flips `typed_errors` to a *shelf* `AppError`
   (a different class object) **while the a2kit App/CLI path still exists**, that isinstance fails
   and the frozen error envelope (Invariant B) silently breaks. Resolution: **flip the a2effect
   import sites only AFTER Phase 6 removes `a2kit.run` / the App path** — at which point no code
   routes through a2kit dispatch. The FastMCP path already owns rendering (`_error_wrap` →
   `to_envelope_dict()`), so it is self-consistent under either class.
3. **Native derivation before the decorator strip.** Build the a2kay-owned marker + derivation
   FIRST and repoint `fastmcp_server._descriptors_for` onto it (a green step, decorators still
   present). THEN the 45-decorator swap is a mechanical 1:1 that the already-native derivation
   reads. This keeps the CLI build (Phase 6) from hard-depending on `_build_descriptors` (which
   Agent B flagged: a CLI that leans on a2kit's descriptor machinery cannot survive Phase 7).

### Refined phase order

- **Phase 2a — Promote a2effect to the shelf.** Author verbatim on the shelf worktree, cut tag.
  Do *not* flip a2kay imports yet (constraint 2). Own change.
- **Phase 6 — Native CLI + native derivation.**
  - **6a** a2kay-owned verb marker + derivation (`name`/`surfaces`/`fn`); repoint
    `fastmcp_server` off `_build_descriptors`. Green.
  - **6b** native argparse CLI over `build_components()`: sub-parser per `router.slug`, one command
    per verb, flags from the pydantic-`Field` signature, `asyncio.run` the bound method, render via
    the shelf `page-tsv.format_response`, map `AppError.kind`→exit code. Re-spec `test_cli_parity`
    as an existence/surface check over a2kay's own registry (not `app.tools()`); keep
    `migration/test_cli.py`'s `main(argv)->int` shape as the testing template.
  - **6c** flip `__main__` off `a2kit.run`; drop `a2kit.packages.cli`. Green.
- **Phase 7 — Strip + evict.** Swap the 45 decorators to the native marker; delete
  `app_from_components` / the `a2kit.App` path; re-home `Principal`; flip the two a2effect imports to
  the shelf; delete comment residue; remove `a2kit` from `pyproject`/`Makefile`; cut+pin the shelf
  tags (`lean-wire`/`page-tsv`/`mcp-result-wire`/`scoped-log`) and extract `uds_transport` →
  `packages/uds-transport`. **Fitness: `grep a2kit src/a2kay` empty.**

### Decisions to lock before 6b (recommendations)

- **CLI framework → argparse** (stdlib, already the `migrate.py`/`precommit.py` pattern). Bonus: lets
  the `typer>=0.25` override — kept only for a2kit-CLI coexistence — eventually drop.
- **`Field(alias=)` on the CLI → honor the alias** (`--type`/`--id`, matching the wire), *changing*
  today's a2kit-CLI behavior which ignores it (`--type-`/`--id-`). Cleaner UX; the CLI has no
  established external scripting contract to protect. Flag if that assumption is wrong.
- **Introspection commands (`schema`/`list-tools`/`--schema`) → drop for v1.** Lean native CLI;
  re-add only if an operator workflow needs them.
- **Output default → type-routed** (`page-tsv` for `Page[T]`/`list[T]`, JSON otherwise) with a
  `--json` raw escape hatch and the `kind`→exit-code contract preserved.
