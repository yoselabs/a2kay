# Blueprint: stack (Stack-specific)

Written by `blueprint check --write` on 2026-10-12; rewritten on every run.

kind: application · stacks: python-uv (from pyproject.toml, uv.lock), dockerfile (from scripts/prune/test.Dockerfile) · surfaces: cli, mcp-server, http-server · traits: stores-data, llm-backed · tracker: beads · checkpoint set: `3ea16ea889f1`

engine: shelf `32bb735b6` · blueprint 0.1.0

concerns checked: stack, framework, gate, backlog, knowledge, secrets, agents · not run: none · audit-only checkpoints included

## Overrides

- `stack.python-uv.coverage` (whole checkpoint): just test enforces coverage report --fail-under=90 through coverage.py, not pytest-cov (shelf-2hl) · decided by owner · until 2026-11-11
- `detection` scope `packaging/macos/build_app.sh`: macOS-only tool the owner runs by hand; nothing in the gate can execute it · decided by owner · until 2027-04-12
- `detection` scope `scripts/mac-update.sh`: macOS-only tool the owner runs by hand; nothing in the gate can execute it · decided by owner · until 2027-04-12
- `stack.python-uv.cli-parse` scope `src/a2kay/cli/verbs.py`: a pre-parser for the global options only; the rest goes to the verbs' strict parse_args · decided by agent · until 2027-04-12

| | checkpoint | set up | working | evidence | remediation | fixed by |
|---|---|---|---|---|---|---|
| ✅ | `stack.tool-pins` | yes | yes | 7 tools pinned and locked: bd 1.3.1, dockerfmt 0.5.4, gitleaks 8.30.1, hadolint 2.15.1, prek 0.5.5, shellcheck 0.11.0, uv 0.13.0 | - | - |
| ✅ | `stack.tools-installed` | yes | yes | installed as pinned: uv 0.13.0, prek 0.5.5, gitleaks 8.30.1, bd 1.3.1 | - | - |
