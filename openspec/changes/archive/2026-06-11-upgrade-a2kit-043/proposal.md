## Why

a2kit is consumed as an editable install (`../a2kit`), which has advanced to **0.43.0** while a2kay's composition was authored against the pre-0.42 API. Three breaking releases (0.42.0 ADR-0028 unified surface, 0.42.1 removal of `expose=`/`visibility=`, 0.43.0 purge of all back-compat shims) removed the exact surfaces a2kay's `build_app` and operator router are built on. Because the install is editable, a2kay is **already importing 0.43.0** — `a2kit.App("a2kay")`, `app.add_router(...)`, and every `expose=`/`visibility=` kwarg now raise at construction/decoration time. The migration is overdue, not optional. The upgrade also resolves a known a2kay defect (MCP tool-name collision) for free.

## What Changes

- **BREAKING (consumed):** Move app composition from imperative `a2kit.App("a2kay") + app.add_router(...)` to the 0.43 subclass model. `build_app` constructs a per-call `App` subclass whose `routers`/`providers` ClassVars close over the runtime `Components` (multi-instance DI preserved; `App.provide()` and `a2kit.run` both survive).
- **BREAKING (consumed):** Replace all `expose=`/`visibility=` verb kwargs (removed in 0.42.1) with `surfaces=`. Operator verbs in `AdminRouter` move to the real `surfaces=("cli",)` operator surface introduced by 0.42.1 — off the MCP agent surface AND off the HTTP API (CLI-only). The apologetic "a2kit has no CLI-only surface" comments and the api-only-as-proxy test scaffolding are deleted, not ported.
- Rewrite the CLI-parity test invariant: CLI is now a first-class surface, so the test asserts data verbs reach MCP and operator verbs are CLI-only (off both mcp and api), against a real `runtime.build`.
- **Fixes MCP `update` collision (open bug B):** 0.43 resolves slug-qualified canonical names (`ontology.update` ≠ `entity.update`) with a build-time `_assert_unique_canonical_names` backstop. The prior silent shadowing on the MCP surface is gone — names are distinct, or the build fails loud naming both offenders.
- Out of scope: the `{id}-{slug}` greedy-split / README-case / nondeterministic-id onboarding defects (bugs A/D/E) — a separate change.

## Capabilities

### New Capabilities
<!-- none: this is a platform/dependency upgrade, not new behavior -->

### Modified Capabilities
- `audit-log`: the "Read surface defaults to CLI-only" requirement is re-expressed in `surfaces=("cli",)` vocabulary (the `visibility="cli"` kwarg it cites no longer exists). Behavior tightens from api-only-unlisted to truly CLI-only: `admin.audit_log` is off MCP **and** off the HTTP API, reachable only via the CLI.

## Impact

- **Code:** `src/a2kay/app.py` (composition model), `src/a2kay/routers/admin.py` (18 surface-placement kwargs), `tests/test_cli_parity.py` and `tests/routers/test_admin_jobs.py` (surface invariants), `src/a2kay/__main__.py` (verified no change — `a2kit.run` survives).
- **Dependencies:** no new deps. The **typer-0.26 vendored-click** conflict (docling forces typer 0.26; a2kit pins standalone `click<9`) is **not** resolved by this upgrade and may surface the moment the migrated CLI actually runs — flagged as a risk to verify, with a follow-up if it blocks CLI invocation.
- **Surfaces:** operator/audit verbs leave the HTTP API entirely (CLI-only). Agent (MCP) surface and data verbs are unaffected in behavior; the MCP `update` tool-name collision is fixed.
- **Verification:** full suite (270 tests) green, `make a2lint`, `ty`, `openspec validate --strict`.
