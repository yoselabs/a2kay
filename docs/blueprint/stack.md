# Blueprint: stack (Stack-specific)

Written by `blueprint check --write` on 2026-10-11; rewritten on every run.

kind: application · stacks: python-uv (from pyproject.toml, uv.lock) · surfaces: - · traits: - · tracker: beads · checkpoint set: `a08fda649746`

engine: shelf `b2f0ecc78` · blueprint 0.1.0

concerns checked: gate, backlog, knowledge, stack, framework, agents · not run: none · audit-only checkpoints included

| | checkpoint | set up | working | evidence | remediation | fixed by |
|---|---|---|---|---|---|---|
| ✅ | `stack.tool-pins` | yes | yes | 3 tools pinned and locked: bd 1.3.1, prek 0.5.5, uv 0.13.0 | - | - |
| ✅ | `stack.tools-installed` | yes | yes | installed as pinned: uv 0.13.0, prek 0.5.5, bd 1.3.1 | - | - |
