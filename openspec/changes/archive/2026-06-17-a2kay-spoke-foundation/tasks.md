## 1. Dependency floor

- [x] 1.1 Bump the a2kit floor to `>=0.44.0` in `pyproject.toml` (editable pin already resolves 0.44; record the version floor) and confirm `uv run pytest -q` stays green.

## 2. Lease registry (tests first)

- [x] 2.1 Write `tests/core/test_leases.py` covering the `job-spoke` registry scenarios: mint → resolve returns the scoped `Principal`; revoke → resolve returns `None` on the next call; a held token resolves to the same `Principal` across many calls (no TTL); tokens are random/unique and never written to disk.
- [x] 2.2 Implement `src/a2kay/core/leases.py`: `LeaseRegistry` with `mint(scopes, subject) -> token` (`secrets.token_urlsafe(32)`, inserts `Principal(subject, scopes=frozenset(...), claims={}, issued_by="a2kay-runner")`), `revoke(token)`, and `resolve(token) -> Principal | None`. In-process `dict` only; never serialized.

## 3. Write serialization (tests first)

- [x] 3.1 Confirm a2kit dispatches `async def` write verbs on the event loop (not a threadpool) so an `asyncio.Lock` is the right primitive; record the finding in the design's Open Questions if it differs (would force a `threading.Lock`).
- [x] 3.2 Write `tests/core/test_write_guard.py`: two concurrent write coroutines through the guard apply one-at-a-time (no interleaved `BEGIN` on the shared connection); a read runs without taking the guard; the guard is released between sequential acquisitions (long-job-releases-writer scenario).
- [x] 3.3 Implement `src/a2kay/core/write_guard.py`: a `WriteGuard` wrapping one process-global `asyncio.Lock`, provided via DI (one per serve process). Expose `async with guard:`.
- [x] 3.4 Wrap the DuckDB-handle write verbs in the guard via a signature-preserving `@serialized_write` innermost decorator — `entity.create/update/delete/move/convert/upload` (the sole concurrent DuckDB writers in `serve`; `move`/`convert` take one acquisition spanning both files). Ontology writes (YAML + in-memory, not the handle) and admin writes (CLI-only, separate process) stay unguarded — see design D3 scope note. Inject a shared `WriteGuard` into EntityRouter via `build_components`.
- [x] 3.5 Confirm reads remain lock-free (single atomic sync store call, no `await` mid-read) and unchanged.

## 4. Spoke auth registration (tests first)

- [x] 4.1 Write `tests/test_spoke.py` (e2e, mirror a2kit's `test_internal_spoke`): build the a2kay app, register the lease auth, stand up the spoke over a tmp `0600` UDS; assert no-token → 401; a minted lease → a write verb (`entity_update`) over the spoke persists through the shared store and is visible to a subsequent read; a public-edge call path is unaffected.
- [x] 4.2 In `src/a2kay/app.py::build_app`, construct the `LeaseRegistry` (in `Components`) and call `app.auth(TokenAuth(resolve=registry.resolve))`. Expose the registry on `Components` so the future scheduler can mint/revoke.

## 5. Serve + deploy reconciliation

- [x] 5.1 Update `docs/deploy.md`: `--transport http` now multiplexes MCP under `/mcp` and API under `/api`; document `--select 'surface=mcp'` to narrow and `--internal-uds PATH` as the optional, off-by-default spoke for first-party jobs.
- [x] 5.2 Update the `Dockerfile` header comment for the `/mcp` + `/api` paths (CMD unchanged); note the spoke is not enabled in the image (no in-container job runner yet).
- [x] 5.3 Update `tests/test_cli_parity.py` / any serve-surface assertion if it asserted MCP-at-root; re-point to `/mcp` + `/api` where applicable.

## 6. Verification

- [x] 6.1 Full gate green across the **whole codebase**, no carve-outs (Definition of Done): `make check` = `ruff check` + `ruff format --check` + `ty check` + `a2lint` (static+rego+runtime) + `pytest` all clean. Includes a repo-wide `ruff format` sweep that cleaned 11 pre-existing unformatted files (semantics-preserving; 305 tests still green after). `make check` now also runs `a2lint` (was lint+typecheck+test only).
- [x] 6.3 Codify the Definition of Done in `AGENTS.md` §1 — the whole-codebase gate with no carve-outs / no "separate change" deferrals — and fold `a2lint` into the `make check` target.
- [x] 6.2 Run `openspec validate a2kay-spoke-foundation --strict` and fix any spec/scenario issues.
