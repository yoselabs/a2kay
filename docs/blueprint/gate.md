# Blueprint: gate (Generic: any repo)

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
| ✅ | `gate.one-command` | yes | yes | `just --dry-run check` resolves | - | - |
| ✅ | `gate.runner` | yes | yes | a justfile holds the gate | - | - |
| ✅ | `gate.ci` | no | - | override by ADR 0079, decided by owner: hosted pipelines retired; full local just check and hooks remain mandatory (saw: no .github/workflows/*.yml) | add a workflow that runs `uv run just check-all` (or `just check`) on push and pull request; a repo that decided on no CI records an override of gate.ci with its reason and `adr = "NNNN"` (the accepted ADR that decided it) | agent |
| - | `gate.ci-no-manifest-edit` | - | - | no .github/workflows: gate.ci reports the missing CI | - | - |
| ✅ | `gate.hooks-recipe` | yes | yes | .pre-commit-config.yaml owns the hooks, bd's five events run from it | - | - |
| ✅ | `gate.runs-blueprint` | yes | yes | `just check` reaches `blueprint check --gate` | - | - |
| ✅ | `gate.guards-have-red-tests` | yes | yes | 2 script(s) (tools/gate_state.py, tools/check_dockerfile_pins.py), each named by a test; tools/check_dockerfile_pins.py unchanged from a blueprint recipe, tested in the shelf | - | - |
| ✅ | `gate.checkers-wired` | yes | yes | 1 checker script(s), each run by the gate | - | - |
| - | `gate.lfs-binaries` | - | - | the repo declares no LFS pattern (.gitattributes has no filter=lfs) | - | - |
