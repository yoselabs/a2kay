# Blueprint: stack/python-uv (Stack-specific)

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
| ✅ | `stack.python-uv.profile` | yes | yes | evidenced profile: toolchain: uv, with a committed lockfile and a declared Python range · formatter: ruff format · linter: ruff check, the shelf's rule set · types: pyrefly, strict preset · spelling: codespell · dependencies: deptry (unused, missing, transitive) · tests: pytest, strict markers · coverage: pytest-cov with a floor · architecture: import-linter (layers, forbidden, independence, acyclic_siblings, protected) for import edges; ruff TID251 banned-api for banned APIs; both read pyproject.toml, one declaration each · hooks: prek runs ruff check and ruff format --check on staged Python files · agent-guidance: docs/agents/python.md: tools per role, placement, naming, comments, traps; python-uv detected from pyproject.toml, uv.lock; ignored paths: packaging/macos/build_app.sh, scripts/mac-update.sh | - | - |
| ✅ | `stack.python-uv.toolchain` | yes | yes | uv, with a committed lockfile and a declared Python range, run by the gate (`uv lock --check`) | - | - |
| ✅ | `stack.python-uv.formatter` | yes | yes | ruff format, run by the gate (`ruff format --check`) | - | - |
| ✅ | `stack.python-uv.linter` | yes | yes | ruff check, the shelf's rule set, run by the gate (`ruff check`) | - | - |
| ✅ | `stack.python-uv.types` | yes | yes | pyrefly, strict preset, run by the gate (`pyrefly check`) | - | - |
| ✅ | `stack.python-uv.dependencies` | yes | yes | deptry (unused, missing, transitive), run by the gate (`deptry`) | - | - |
| ✅ | `stack.python-uv.tests` | yes | yes | pytest, strict markers, run by the gate (`pytest`) | - | - |
| ✅ | `stack.python-uv.coverage` | yes | yes | coverage.py's `coverage report --fail-under=<N>`, run by the gate | - | - |
| ✅ | `stack.python-uv.spelling` | yes | yes | codespell, run by the gate (`codespell`) | - | - |
| ✅ | `stack.python-uv.architecture` | yes | yes | import-linter (layers, forbidden, independence, acyclic_siblings, protected) for import edges; ruff TID251 banned-api for banned APIs; both read pyproject.toml, one declaration each, run by the gate (`lint-imports`) | - | - |
| ✅ | `stack.python-uv.hooks` | yes | yes | prek runs ruff check and ruff format --check on staged Python files | - | - |
| ✅ | `stack.python-uv.agent-guidance` | yes | yes | docs/agents/python.md: tools per role, placement, naming, comments, traps | - | - |
| ✅ | `stack.python-uv.python-pin` | yes | yes | .python-version 3.12 | - | - |
| ✅ | `stack.python-uv.python-range` | yes | no | override not-supported until 2027-01-29, decided by owner: onnxruntime has no wheel for CPython 3.15; uv tool install picked 3.15 and failed to resolve (saw: upper bound on requires-python: . (>=3.12,<3.15)) | drop the cap: ">=X.Y" only; a cap blocks installs on new Pythons | agent |
| ✅ | `stack.python-uv.python-range-tested` | yes | yes | every lower bound is the pin 3.12 or has a CI run | - | - |
| ✅ | `stack.python-uv.python-ci` | yes | yes | no .github/workflows; nothing to read the pin | - | - |
| ✅ | `stack.python-uv.uv-version` | yes | yes | pyproject.toml: required-version >=0.13.0 | - | - |
| ✅ | `stack.python-uv.uv-ci` | yes | yes | no setup-uv step and no image copies uv; a mise-action CI installs the mise.toml pin | - | - |
| ✅ | `stack.python-uv.cli-parse` | yes | yes | no parse_known_args or add_help=False outside tests, or each one excused by an [[override]]: src/a2kay/cli/fast.py:64 by override (a pre-parser for the global options only; the rest goes to the verb's strict parse_args, or to the full CLI); src/a2kay/cli/fast.py:66 by override (a pre-parser for the global options only; the rest goes to the verb's strict parse_args, or to the full CLI); src/a2kay/cli/verbs.py:186 by override (a pre-parser for the global options only; the rest goes to the verbs' strict parse_args); src/a2kay/cli/verbs.py:188 by override (a pre-parser for the global options only; the rest goes to the verbs' strict parse_args) | - | - |
| ✅ | `stack.python-uv.cli-help-tested` | yes | yes | 1 console script(s) and 14 directly run script(s), each run with --help by a test | - | - |
