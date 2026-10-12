## Context

`verbs.main` today: parse globals → build the full argparse tree from `ROUTER_TYPES` (imports
`a2kay.app`) → `build_components` (loads the ontology, takes the owner lock, opens the stores) →
on `OwnerConflictError`, `_through_server`, which imports `mcp_bridge` and `fastmcp` and calls the
`cli.url` endpoint. Import costs measured on the dev box (cold, one process each): bare Python
10 ms, `a2kay.core.layout` + `owner_lock` 139 ms, `httpx` 126 ms, `mcp` client 491 ms, `fastmcp`
469 ms, `mcp_bridge` 855 ms, `a2kay.app` 468 ms, `a2kay.cli.verbs` with its parser 519 ms.

## Goals / Non-Goals

**Goals:** beside a running server, a CLI verb returns in under 0.5 s; scenarios drive the CLI
in-process through the real endpoint; the routers stay the one source of the CLI's verbs.

**Non-Goals:** the owner path (no server) keeps its cost: it opens the vault, which needs the
app. The agent endpoint and `serve` are unchanged.

## Decisions

### D1. The decision is `cli.url`, then the call, then the lock

The CLI reads `cli.url`. Present: it calls the server. If the connection is refused and the owner
lock is free, the file is stale: the CLI runs as the owner (and the server it would have reached
does not exist). Refused while the lock is held: today's wait for a starting server. Absent: today's
path. This needs no lock probe in the common case, and works in the server's own process, where
the re-entrant lock cannot tell "held by me" from "free".

*Alternative:* probe the lock first. Rejected: within the owner's process the probe succeeds
(re-entrant), which is the scenario case; and the call answers the question anyway.

### D2. A light JSON-mode MCP client, in the shelf

The call is three HTTP requests over `httpx`: `initialize` (its `serverInfo.version` feeds the
version-skew check), `notifications/initialized`, `tools/call`, with the CLI token header. It
relies on the endpoint answering JSON, which a2kay's CLI endpoint and spoke both do. Cost ~130 ms
of imports against ~1.3 s.

It is substrate, and the job runtime wants it too (`SpokeClient` imports `fastmcp` in every job
process). Shelf rule: promote it rather than write it locally. Two shapes, for the shelf session
to choose: evolve `mcp-bridge` with a client that has no `fastmcp` import, or a new piece (a
consumer-held type: endpoint URL plus headers, `call(name, args)`, `server_version`).

### D3. The verb table is a cache the routers write

The parser needs, per verb: router slug, verb name, summary, and each flag's spelling, `dest`,
type, choices, default and required-ness, plus the wire name `_wire_args` maps to. Today that comes
from walking `ROUTER_TYPES` (verb derivation). It becomes a JSON table derived by the same walk and
written to `~/.cache/a2kay/cli-verbs-<identity>.json` on the first run after an upgrade (or by
`a2kay doctor`); later runs build the parser from it with no router import. Keyed by the full build
identity, so a code change never reads a stale table. A git-less install (bare version) keys on the
version and the package's file mtimes.

*Alternative:* build the parser from the server's `tools/list` schemas. Rejected: a second
derivation (JSON Schema → argparse) that `test_cli_parity` would have to keep equal to the first.

### D4. Rendering and exit codes stay one implementation

`_render`, `_exit_for`, `_render_error` and the error rehydration move to a module the fast path
can import without the app (they read payload dicts and the error envelope). The owner path calls
the same functions, so both print the same thing and exit with the same code (the requirement).

### D5. Scenarios call `a2kay_main` on a worker thread

`run_owner` keeps the owner's view: cwd the vault, stdout and stderr captured, exit code. While
the scenario serves, it runs `a2kay_main(argv)` with `asyncio.to_thread`, so the server keeps
answering on the loop. Output capture is process-wide (`redirect_stdout`), which holds because
the server writes nothing to stdout. Scenarios that are about the process boundary carry
`@process` and keep `_child`.

## Risks / Trade-offs

- A cache bug shows up as a CLI flag that does not match the code. Mitigation: the key is the build
  identity; `test_cli_parity` compares the cached table with a fresh walk.
- Stale `cli.url` after a crash costs one refused connection (milliseconds), then today's path.
- The shelf piece adds a cross-repo step; the a2kay change can land with a local client first only
  if the shelf session prefers that order.

## Migration Plan

No data migration. The first CLI run after the upgrade pays one router walk to write the table.

## Open Questions

- D2's shape is the shelf's call (evolve `mcp-bridge` or a new piece).
- Should `a2kay doctor` warm the verb-table cache, so the first real command is fast too?
