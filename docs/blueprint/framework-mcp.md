# Blueprint: framework/mcp (Framework-specific)

Written by `blueprint check --write` on 2026-11-09; rewritten on every run.

kind: application · stacks: python-uv (from pyproject.toml, uv.lock), compose (from compose.yml), dockerfile (from Dockerfile) · surfaces: cli, mcp-server, http-server · traits: stores-data, llm-backed · tracker: beads · checkpoint set: `e93599a25bdc`

engine: blueprint 0.1.0

concerns checked: stack, framework, gate, backlog, knowledge, secrets, agents · not run: none · audit-only checkpoints not run (12)

## Overrides

- `stack.python-uv.coverage` (whole checkpoint): just test enforces coverage report --fail-under=90 through coverage.py, not pytest-cov (shelf-2hl) · decided by owner · until 2026-11-11
- `detection` scope `packaging/macos/build_app.sh`: macOS-only tool the owner runs by hand; nothing in the gate can execute it · decided by owner · until 2027-04-12
- `detection` scope `scripts/mac-update.sh`: macOS-only tool the owner runs by hand; nothing in the gate can execute it · decided by owner · until 2027-04-12
- `stack.python-uv.cli-parse` scope `src/a2kay/cli/verbs.py`: a pre-parser for the global options only; the rest goes to the verbs' strict parse_args · decided by agent · until 2027-04-12
- `stack.python-uv.cli-parse` scope `src/a2kay/cli/fast.py`: a pre-parser for the global options only; the rest goes to the verb's strict parse_args, or to the full CLI · decided by agent · until 2027-04-12
- `stack.python-uv.python-range` (whole checkpoint): onnxruntime has no wheel for CPython 3.15; uv tool install picked 3.15 and failed to resolve · decided by owner · until 2027-01-29
- `gate.ci` (whole checkpoint): hosted pipelines retired; full local just check and hooks remain mandatory · decided by owner · by ADR 0079

| | checkpoint | set up | working | evidence | remediation | fixed by |
|---|---|---|---|---|---|---|
| ✅ | `framework.mcp.profile` | yes | yes | provisional profile, in .: framework-version: fastmcp (standalone, PrefectHQ) in [project].dependencies with a lower bound and a major cap, resolved in uv.lock; the negotiated protocol version is asserted in one test so an SDK bump that moves it shows as a diff · project-hygiene: stdout belongs to the protocol: no print() in server code (ruff T20 on, per-file ignore only for tests and the CLI module), logging goes to stderr; a stdio subprocess test proves the stream holds only JSON-RPC · build: a stdio smoke test starts the real entrypoint (`python -m <pkg>` or the console script) as a subprocess with fastmcp's StdioTransport, completes the handshake, lists tools, makes one call and one bad call; it runs inside `just check` as an ordinary pytest test · tests: in-memory contract tests: `Client(server)` against the built FastMCP object, no subprocess, no network; Gherkin through the shelf's mcp-steps where the steps are shared; a bad-argument call returns an is_error result an agent can act on · surface-integrity: the tool list is a committed snapshot: wire JSON of list_tools (names, descriptions, inputSchema, outputSchema, annotations), sorted, diffed by a test; plus property tests over the live list: every tool has a description, annotations that are set (not the pessimistic defaults), and inputSchema.additionalProperties false · architecture: the domain core does not import fastmcp; the server module is a thin adapter (register tools, map errors, set annotations) that calls core functions; auth and transport options are read from one config object, not from tool bodies · agent-guidance: docs/agents/mcp.md (tool descriptions are for models, annotations, error shape, stdout rule, snapshot regeneration, what never to hand-edit), linked from AGENTS.md; provisional: written, not yet proven in a second repo | - | - |
| ✅ | `framework.mcp.framework-version` | yes | yes | fastmcp (standalone, PrefectHQ) in [project].dependencies with a lower bound and a major cap, resolved in uv.lock; the negotiated protocol version is asserted in one test so an SDK bump that moves it shows as a diff | - | - |
| ✅ | `framework.mcp.project-hygiene` | yes | yes | stdout belongs to the protocol: no print() in server code (ruff T20 on, per-file ignore only for tests and the CLI module), logging goes to stderr; a stdio subprocess test proves the stream holds only JSON-RPC | - | - |
| - | `framework.mcp.binary-assets` | - | - | an MCP server ships no binary assets; resources it serves are produced by code and covered by the contract tests | - | - |
| - | `framework.mcp.embedded-script-lint` | - | - | Python only: ruff in the python-uv profile is the lint; there is no second script language | - | - |
| ✅ | `framework.mcp.build` | yes | yes | a stdio smoke test starts the real entrypoint (`python -m <pkg>` or the console script) as a subprocess with fastmcp's StdioTransport, completes the handshake, lists tools, makes one call and one bad call; it runs inside `just check` as an ordinary pytest test, run by the gate (`pytest`) | - | - |
| ✅ | `framework.mcp.tests` | yes | yes | in-memory contract tests: `Client(server)` against the built FastMCP object, no subprocess, no network; Gherkin through the shelf's mcp-steps where the steps are shared; a bad-argument call returns an is_error result an agent can act on, run by the gate (`pytest`) | - | - |
| ✅ | `framework.mcp.surface-integrity` | yes | yes | the tool list is a committed snapshot: wire JSON of list_tools (names, descriptions, inputSchema, outputSchema, annotations), sorted, diffed by a test; plus property tests over the live list: every tool has a description, annotations that are set (not the pessimistic defaults), and inputSchema.additionalProperties false, run by the gate (`pytest`) | - | - |
| ✅ | `framework.mcp.architecture` | yes | yes | the domain core does not import fastmcp; the server module is a thin adapter (register tools, map errors, set annotations) that calls core functions; auth and transport options are read from one config object, not from tool bodies, run by the gate (`lint-imports`) | - | - |
| - | `framework.mcp.ci` | - | - | no MCP-specific CI step: the stdio and in-memory tests run inside `just check`, which the python-uv ci row already runs from the lockfile; no server binary or service to install | - | - |
| - | `framework.mcp.hooks` | - | - | no MCP-specific hook: the snapshot and contract tests are in the gate, and a hook that built the server per commit would repeat the gate | - | - |
| ✅ | `framework.mcp.agent-guidance` | yes | yes | docs/agents/mcp.md (tool descriptions are for models, annotations, error shape, stdout rule, snapshot regeneration, what never to hand-edit), linked from AGENTS.md | - | - |
