# Blueprint

Written by `blueprint check --write` on 2026-10-12; rewritten on every run.

kind: application · stacks: python-uv (from pyproject.toml, uv.lock) · surfaces: cli, mcp-server, http-server · traits: stores-data, llm-backed · tracker: beads · checkpoint set: `d7b94b9e55c0`

engine: shelf `c91558c46` · blueprint 0.1.0

concerns checked: stack, framework, gate, backlog, knowledge, secrets, agents · not run: none · audit-only checkpoints included

## Overrides

- `stack.python-uv.coverage` (whole checkpoint): just test enforces coverage report --fail-under=90 through coverage.py, not pytest-cov (shelf-2hl) · decided by owner · until 2026-11-11
- `detection` scope `packaging/macos/build_app.sh`: macOS-only tool the owner runs by hand; nothing in the gate can execute it · decided by owner · until 2027-04-12
- `detection` scope `scripts/mac-update.sh`: macOS-only tool the owner runs by hand; nothing in the gate can execute it · decided by owner · until 2027-04-12
- `stack.python-uv.cli-parse` scope `src/a2kay/cli/verbs.py`: a pre-parser for the global options only; the rest goes to the verbs' strict parse_args · decided by agent · until 2027-04-12

| layer | concern | ✅ | ❌ | ⚠️ | 🔒 | first to fix |
|---|---|---|---|---|---|---|
| Generic: any repo | gate | 11 | 0 | 0 | 0 | - |
|  | backlog | 8 | 0 | 0 | 0 | - |
|  | knowledge | 3 | 0 | 0 | 0 | - |
|  | secrets | 1 | 0 | 0 | 0 | - |
| Stack-specific | stack/python-uv | 20 | 0 | 0 | 0 | - |
|  | stack | 2 | 0 | 0 | 0 | - |
| Framework-specific | framework/mcp | 8 | 0 | 0 | 0 | - |
| Agent harness | agents | 7 | 0 | 0 | 0 | - |
