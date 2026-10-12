# Blueprint: stack (Stack-specific)

Written by `blueprint check --write` on 2026-10-12; rewritten on every run.

kind: application · stacks: python-uv (from pyproject.toml, uv.lock), dockerfile (from Dockerfile, scripts/prune/test.Dockerfile), shell-scripts (from packaging/macos/build_app.sh) · surfaces: - · traits: - · tracker: beads · checkpoint set: `ecd334830a5c`

engine: shelf `7bb3db68e` · blueprint 0.1.0

concerns checked: gate, backlog, knowledge, stack, secrets, framework, agents · not run: none · audit-only checkpoints included

| | checkpoint | set up | working | evidence | remediation | fixed by |
|---|---|---|---|---|---|---|
| ✅ | `stack.tool-pins` | yes | yes | 7 tools pinned and locked: bd 1.3.1, dockerfmt 0.5.4, gitleaks 8.30.1, hadolint 2.15.1, prek 0.5.5, shellcheck 0.11.0, uv 0.13.0 | - | - |
| ✅ | `stack.tools-installed` | yes | yes | installed as pinned: uv 0.13.0, prek 0.5.5, gitleaks 8.30.1, bd 1.3.1 | - | - |
