## 1. Tests first (per AGENTS.md §2)

- [x] 1.1 Add `tests/test_server_instructions.py`: build the App via `app_from_components(build_components(...))` with no env override and assert `app.config.mcp.instructions` is a non-empty string that mentions `intro` (the default connect-time pitch is populated).
- [x] 1.2 Add a test that sets `A2KIT_MCP__INSTRUCTIONS` (via `monkeypatch.setenv`) to a custom value, builds the App, and asserts `app.config.mcp.instructions` equals the env value (env beats code; a2kay does not overwrite).
- [x] 1.3 Add a test asserting the pitch is decoupled: building the App does not read `.a2kay/prompt.md` (e.g. the App builds with no prompt.md present and instructions is still populated), and `intro`/`copilot` behavior is unchanged (a `meta.intro` call still returns its sections).
- [x] 1.4 Confirm the existing `test_meta_router.py` "discovery does not require server.instructions" coverage still holds (intro callable regardless); add an assertion there only if a gap exists.

## 2. Implementation

- [x] 2.1 Add a module-level `_INTRO_PITCH` constant (~200-300 char) in `src/a2kay/app.py`: a fixed, generic "call `intro` first to learn the ontology, conventions, skills, and active context" pitch (no exact section enumeration, so it stays correct as `intro` evolves).
- [x] 2.2 In `app_from_components`, construct `cfg = A2kitConfig()` (env-aware), then `if cfg.mcp.instructions is None: cfg.mcp.instructions = _INTRO_PITCH`, and pass `config=cfg` into the `_Kay` App subclass. Import `A2kitConfig` / `McpConfig` as needed from a2kit.
- [x] 2.3 Correct the misleading `_PROMPT_STUB` comment in `src/a2kay/core/layout.py` (it currently says "server-instructions seed surfaced to agents on connect"): restate that it feeds the `intro` `copilot` section, not `server.instructions`.

## 3. Gate

- [x] 3.1 Whole-codebase `make check` green per AGENTS.md §1 (ruff check + ruff format + ty + a2lint + pytest, no carve-outs).
- [x] 3.2 Update ADR 0015's deferred "server.instructions workaround" note to DELIVERED (native `mcp.instructions`, env-overridable, best-effort) and flip the backlog's sliver (1) entry to delivered.
