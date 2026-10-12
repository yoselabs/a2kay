# Blueprint

Written by `blueprint check --write` on 2026-10-12; rewritten on every run.

kind: application · stacks: python-uv (from pyproject.toml, uv.lock), dockerfile (from Dockerfile, scripts/prune/test.Dockerfile), shell-scripts (from packaging/macos/build_app.sh) · surfaces: - · traits: - · tracker: beads · checkpoint set: `ecd334830a5c`

engine: shelf `7bb3db68e` · blueprint 0.1.0

concerns checked: gate, backlog, knowledge, stack, secrets, framework, agents · not run: none · audit-only checkpoints included

| layer | concern | ✅ | ❌ | ⚠️ | 🔒 | first to fix |
|---|---|---|---|---|---|---|
| Generic: any repo | gate | 11 | 0 | 0 | 0 | - |
|  | backlog | 8 | 0 | 0 | 0 | - |
|  | knowledge | 3 | 0 | 0 | 0 | - |
|  | secrets | 1 | 0 | 0 | 0 | - |
| Stack-specific | stack/python-uv | 18 | 0 | 0 | 0 | - |
|  | stack/dockerfile | 6 | 0 | 0 | 0 | - |
|  | stack/shell-scripts | 3 | 0 | 0 | 0 | - |
|  | stack | 2 | 0 | 0 | 0 | - |
| Framework-specific | framework/mcp | 8 | 0 | 0 | 0 | - |
| Agent harness | agents | 6 | 0 | 0 | 0 | - |
