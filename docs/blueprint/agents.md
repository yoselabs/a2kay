# Blueprint: agents (Agent harness)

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
| ✅ | `agents.instructions` | yes | yes | AGENTS.md is the only instructions file | - | - |
| ✅ | `agents.bd-metrics-off` | yes | yes | BD_DISABLE_METRICS=1 in .claude/settings.json | - | - |
| ✅ | `agents.session-hooks` | yes | yes | SessionStart runs bd prime; Stop flags in-progress beads | - | - |
| ✅ | `agents.pocock-skills` | yes | yes | mattpocock marketplace declared and mattpocock-skills enabled in .claude/settings.json | - | - |
| ✅ | `agents.worktrees` | yes | yes | ignored: .claude/worktrees/, .worktrees/; the rule is in docs/agents/working-with-agents.md | - | - |
| ✅ | `agents.culture-files` | yes | yes | 10 conventions files: constitution, working-with-agents, gate, testing, architecture, domain, issue-tracker, python, compose, mcp; no placeholder in the instruction files | - | - |
| ✅ | `agents.managed-block` | yes | yes | managed block current | - | - |
