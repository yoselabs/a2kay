# Blueprint: backlog (Generic: any repo)

Written by `blueprint check --write` on 2026-10-11; rewritten on every run.

kind: application · stacks: python-uv (from pyproject.toml, uv.lock) · surfaces: - · traits: - · tracker: beads · checkpoint set: `a08fda649746`

engine: shelf `b2f0ecc78` · blueprint 0.1.0

concerns checked: gate, backlog, knowledge, stack, framework, agents · not run: none · audit-only checkpoints included

| | checkpoint | set up | working | evidence | remediation | fixed by |
|---|---|---|---|---|---|---|
| ✅ | `backlog.tracker` | yes | yes | beads initialised (.beads/config.yaml) | - | - |
| ✅ | `backlog.strict-config` | yes | yes | 8 strict settings in effect from .beads/config.yaml | - | - |
| ✅ | `backlog.lock-ignored` | yes | yes | .beads.gate.lock is git-ignored | - | - |
| ✅ | `backlog.no-tracked-export` | yes | yes | no JSONL under .beads is tracked | - | - |
| ✅ | `backlog.no-local-override` | yes | yes | no local file or session env overrides bd | - | - |
| ✅ | `backlog.lint` | yes | yes | `bd lint` passes for open, blocked beads | - | - |
| ✅ | `backlog.no-tracker-file` | yes | yes | beads is the only backlog | - | - |
