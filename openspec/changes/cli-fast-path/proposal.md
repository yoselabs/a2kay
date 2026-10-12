## Why

Beside a running server, every `a2kay …` the owner types takes 2–3 s, and almost none of it is the
call. Profiled 2026-10-12 (`admin locate`, cProfile, 2.5 s total): about 2.0 s is imports and 0.4 s
is loading the ontology, all before the CLI finds out a server owns the vault. The call itself
takes ~10 ms. The CLI imports the whole app and the MCP stack (`mcp_bridge` 855 ms, `a2kay.app`
468 ms), builds its argument parser from the router classes (519 ms), and tries to open the vault.
Only the owner lock's refusal (`OwnerConflictError`) sends it to the server.

The same ordering is why the use-case scenarios start a separate CLI process for each owner
command (a2kay-6789). The owner lock is re-entrant within a process, so a CLI running inside the
scenario's own process would open the vault beside the server, not go through it. History, owner
and job scenarios run 2–3 such commands and take 5–8 s each, against the 3.5 s limit (AGENTS.md §2).

## What Changes

- **The CLI decides first.** If the vault's `cli.url` exists, the CLI calls the server before it
  imports the app, builds components or opens anything. Only when no endpoint answers and the lock
  is free (a `cli.url` a stopped server left) does it fall back to running as the owner. No
  `cli.url` means today's path: run as the owner, or wait for a server that holds the lock but is
  still starting.
- **A light client.** The through-server path imports neither `a2kay.app`, `fastmcp` nor `mcp`.
  The CLI endpoint already answers plain JSON (`json_response=True`), so the call is plain HTTP:
  initialize (for the version handshake), then `tools/call`.
- **Arguments without the routers.** The CLI's verb table (router, verb, flags, types, help) is
  written to a cache keyed by the build identity the first time a CLI runs after an upgrade, and
  read from it after that. The routers stay the one source; the cache is derived.
- **Scenarios run the CLI in the test process,** on a worker thread, through the same socket and
  the same server: no process start, no imports. One or two scenarios keep a real `a2kay`
  process, for what only a process shows (inherited stdin a2kay-eabf, exit codes, the environment).

## Capabilities

### Modified Capabilities

- `serve-single-owner`: a CLI verb beside a server is decided and called before the vault is
  opened or the app loaded; a cheap path with a latency bound.

## Impact

- `src/a2kay/cli/verbs.py` (decide first; the verb-table cache), `src/a2kay/cli/through_server.py`
  (the light client), `src/a2kay/__main__.py` (routing before heavy imports).
- `tests/usecases/steps/owner.py` (`_child` becomes an in-process call on a thread; a tagged
  subset keeps the real process), `tests/test_cli_through_server.py`, `tests/test_cli_parity.py`.
- **Shelf seam.** The light client is substrate: a call to a tool on a JSON-mode MCP endpoint, with
  no MCP SDK. The job runtime needs the same thing (each job process imports `fastmcp` today, part
  of its 1–3 s). Proposed as a shelf piece, adopted by both the CLI and `jobsdk`; the shelf
  session decides between evolving `mcp-bridge` and a new package (design, D2).
- Measured target: `a2kay admin history_status` beside a running server returns within 0.5 s on
  the dev box (today 2.3–3 s).
