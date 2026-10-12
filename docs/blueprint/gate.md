# Blueprint: gate (Generic: any repo)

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
| ✅ | `gate.one-command` | yes | yes | `just --dry-run check` resolves | - | - |
| ✅ | `gate.runner` | yes | yes | a justfile holds the gate | - | - |
| ✅ | `gate.ci` | yes | yes | 1 workflow(s) run the gate, pinned, with permissions | - | - |
| ✅ | `gate.ci-no-manifest-edit` | yes | yes | 1 workflow(s): no step before the gate edits a manifest or re-locks | - | - |
| ✅ | `gate.hooks-recipe` | yes | yes | .pre-commit-config.yaml owns the hooks, bd's five events run from it | - | - |
| ✅ | `gate.hooks-installed` | yes | yes | prek's hooks installed in .git/hooks; no bd block injected | - | - |
| ✅ | `gate.runs-blueprint` | yes | yes | `just check` reaches `blueprint check --gate` | - | - |
| ✅ | `gate.guards-have-red-tests` | yes | yes | 1 script(s) (tools/check_dockerfile_pins.py), each named by a test; tools/check_dockerfile_pins.py unchanged from a blueprint recipe, tested in the shelf | - | - |
| ✅ | `gate.clean-clone` | yes | yes | fresh-clone gate passed in 213s (budget 228s) | - | - |
| ✅ | `gate.checkers-wired` | yes | yes | 1 checker script(s), each run by the gate | - | - |
| ✅ | `gate.default-branch` | yes | yes | the default branch is main | - | - |
| ✅ | `gate.git-remote` | yes | yes | origin: git@github.com:yoselabs/a2kay.git | - | - |
| ✅ | `gate.ci-green` | yes | yes | main 20bd4eb: ci green | - | - |
| - | `gate.lfs-binaries` | - | - | the repo declares no LFS pattern (.gitattributes has no filter=lfs) | - | - |
| - | `gate.lfs-installed` | - | - | the repo declares no LFS pattern (.gitattributes has no filter=lfs) | - | - |
