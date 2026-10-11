# Blueprint

Written by `blueprint check --write` on 2026-10-11; rewritten on every run.

kind: application · stacks: python-uv (from pyproject.toml, uv.lock), dockerfile (from Dockerfile, scripts/prune/test.Dockerfile), shell-scripts (from packaging/macos/build_app.sh) · surfaces: - · traits: - · tracker: beads · checkpoint set: `6dcec71a7fd7`

engine: shelf `05281ae62` · blueprint 0.1.0

concerns checked: gate, backlog, knowledge, stack, secrets, framework, agents · not run: none · audit-only checkpoints included

| layer | concern | ✅ | ❌ | ⚠️ | 🔒 | first to fix |
|---|---|---|---|---|---|---|
| Generic: any repo | gate | 10 | 0 | 0 | 0 | - |
|  | backlog | 7 | 0 | 0 | 0 | - |
|  | knowledge | 3 | 0 | 0 | 0 | - |
|  | secrets | 1 | 0 | 0 | 0 | - |
| Stack-specific | stack/python-uv | 18 | 0 | 0 | 0 | - |
|  | stack/dockerfile | 3 | 0 | 0 | 3 | blueprint gap |
|  | stack/shell-scripts | 3 | 0 | 0 | 0 | - |
|  | stack | 2 | 0 | 0 | 0 | - |
| Framework-specific | framework/mcp | 8 | 0 | 0 | 0 | - |
| Agent harness | agents | 6 | 0 | 0 | 0 | - |
