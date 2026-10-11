# Blueprint: agents (Agent harness)

Written by `blueprint check --write` on 2026-10-11; rewritten on every run.

kind: application · stacks: python-uv (from pyproject.toml, uv.lock) · surfaces: - · traits: - · tracker: beads · checkpoint set: `a08fda649746`

engine: shelf `b2f0ecc78` · blueprint 0.1.0

concerns checked: gate, backlog, knowledge, stack, framework, agents · not run: none · audit-only checkpoints included

| | checkpoint | set up | working | evidence | remediation | fixed by |
|---|---|---|---|---|---|---|
| ✅ | `agents.instructions` | yes | yes | CLAUDE.md is a symlink to AGENTS.md | - | - |
| ✅ | `agents.bd-metrics-off` | yes | yes | BD_DISABLE_METRICS=1 in .claude/settings.json | - | - |
| ✅ | `agents.session-hooks` | yes | yes | SessionStart runs bd prime; Stop flags in-progress beads | - | - |
| ✅ | `agents.worktrees` | yes | yes | ignored: .claude/worktrees/, .worktrees/; the rule is in docs/agents/working-with-agents.md | - | - |
| - | `agents.worktrees-in-sync` | - | - | no linked worktrees | - | - |
| ✅ | `agents.culture-files` | yes | yes | 9 conventions files: constitution, working-with-agents, gate, testing, architecture, domain, issue-tracker, python, mcp; no placeholder in the instruction files | - | - |
| ✅ | `agents.managed-block` | yes | yes | managed block current | - | - |
