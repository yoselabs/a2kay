# Blueprint: gate (Generic: any repo)

Written by `blueprint check --write` on 2026-10-11; rewritten on every run.

kind: application · stacks: python-uv (from pyproject.toml, uv.lock) · surfaces: - · traits: - · tracker: beads · checkpoint set: `a08fda649746`

engine: shelf `b2f0ecc78` · blueprint 0.1.0

concerns checked: gate, backlog, knowledge, stack, framework, agents · not run: none · audit-only checkpoints included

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
| ✅ | `gate.clean-clone` | yes | yes | fresh-clone gate passed in 153s (budget 228s) | - | - |
| - | `gate.checkers-wired` | - | - | no check_*/lint_* script under tools/ or scripts/ | - | - |
| ✅ | `gate.default-branch` | yes | yes | the default branch is main | - | - |
| ✅ | `gate.git-remote` | yes | yes | origin: git@github.com:yoselabs/a2kay.git | - | - |
| - | `gate.lfs-binaries` | - | - | the repo declares no LFS pattern (.gitattributes has no filter=lfs) | - | - |
| - | `gate.lfs-installed` | - | - | the repo declares no LFS pattern (.gitattributes has no filter=lfs) | - | - |
