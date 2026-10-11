# Blueprint: secrets (Generic: any repo)

Written by `blueprint check --write` on 2026-10-11; rewritten on every run.

kind: application · stacks: python-uv (from pyproject.toml, uv.lock), dockerfile (from Dockerfile, scripts/prune/test.Dockerfile), shell-scripts (from packaging/macos/build_app.sh) · surfaces: - · traits: - · tracker: beads · checkpoint set: `6dcec71a7fd7`

engine: shelf `05281ae62` · blueprint 0.1.0

concerns checked: gate, backlog, knowledge, stack, secrets, framework, agents · not run: none · audit-only checkpoints included

| | checkpoint | set up | working | evidence | remediation | fixed by |
|---|---|---|---|---|---|---|
| - | `secrets.encrypted` | - | - | no sops files and no .sops.yaml: this repo seals no secrets | - | - |
| - | `secrets.rule-coverage` | - | - | no sops files and no .sops.yaml: this repo seals no secrets | - | - |
| ✅ | `secrets.scanner` | yes | yes | the gate runs gitleaks | - | - |
