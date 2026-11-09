# Blueprint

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

| layer | concern | ✅ | ❌ | ⚠️ | 🔒 | first to fix |
|---|---|---|---|---|---|---|
| Generic: any repo | gate | 7 | 0 | 0 | 0 | - |
|  | backlog | 6 | 0 | 0 | 0 | - |
|  | knowledge | 3 | 0 | 0 | 0 | - |
|  | secrets | 0 | 0 | 0 | 0 | - |
| Stack-specific | stack/python-uv | 20 | 0 | 0 | 0 | - |
|  | stack/compose | 8 | 0 | 0 | 0 | - |
|  | stack/dockerfile | 6 | 0 | 0 | 0 | - |
|  | stack | 1 | 0 | 0 | 0 | - |
| Framework-specific | framework/mcp | 8 | 0 | 0 | 0 | - |
| Agent harness | agents | 7 | 0 | 0 | 0 | - |

audit-only checkpoints not run: 12; these counts omit them, add `--audit`.
