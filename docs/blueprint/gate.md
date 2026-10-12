# Blueprint: gate (Generic: any repo)

Written by `blueprint check --write` on 2026-10-12; rewritten on every run.

kind: application · stacks: python-uv (from pyproject.toml, uv.lock) · surfaces: cli, mcp-server, http-server · traits: stores-data, llm-backed · tracker: beads · checkpoint set: `d7b94b9e55c0`

engine: shelf `c91558c46` · blueprint 0.1.0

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
| - | `gate.guards-have-red-tests` | - | - | `just check` runs no repo-local Python script | - | - |
| ✅ | `gate.clean-clone` | yes | yes | fresh-clone gate passed in 151s (budget 228s) | - | - |
| - | `gate.checkers-wired` | - | - | no check_*/lint_* script under tools/ or scripts/ | - | - |
| ✅ | `gate.default-branch` | yes | yes | the default branch is main | - | - |
| ✅ | `gate.git-remote` | yes | yes | origin: git@github.com:yoselabs/a2kay.git | - | - |
| ✅ | `gate.ci-green` | yes | yes | main 2f569c4: ci green | - | - |
| - | `gate.lfs-binaries` | - | - | the repo declares no LFS pattern (.gitattributes has no filter=lfs) | - | - |
| - | `gate.git-config-clean` | - | - | not the main checkout of a non-bare clone (a linked worktree or no git repository) | - | - |
| - | `gate.lfs-installed` | - | - | the repo declares no LFS pattern (.gitattributes has no filter=lfs) | - | - |
