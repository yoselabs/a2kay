# Blueprint: stack/shell-scripts (Stack-specific)

Written by `blueprint check --write` on 2026-10-11; rewritten on every run.

kind: application · stacks: python-uv (from pyproject.toml, uv.lock), dockerfile (from Dockerfile, scripts/prune/test.Dockerfile), shell-scripts (from packaging/macos/build_app.sh) · surfaces: - · traits: - · tracker: beads · checkpoint set: `6dcec71a7fd7`

engine: shelf `05281ae62` · blueprint 0.1.0

concerns checked: gate, backlog, knowledge, stack, secrets, framework, agents · not run: none · audit-only checkpoints included

| | checkpoint | set up | working | evidence | remediation | fixed by |
|---|---|---|---|---|---|---|
| ✅ | `stack.shell-scripts.profile` | yes | yes | provisional profile: linter: shellcheck 0.11.0 (koalaman/shellcheck; mise `shellcheck`) at its default severity on every tracked script; each disable inline with a reason; provisional: written, not yet proven in a second repo; shell-scripts detected from packaging/macos/build_app.sh | - | - |
| - | `stack.shell-scripts.toolchain` | - | - | a script has no language version; shellcheck is pinned in mise.toml (ADR 0024) | - | - |
| - | `stack.shell-scripts.formatter` | - | - | helper scripts beside the main language: shfmt and its .editorconfig cost more than a few files' layout is worth; five or more scripts make this the full shell stack, which formats | - | - |
| ✅ | `stack.shell-scripts.linter` | yes | yes | shellcheck 0.11.0 (koalaman/shellcheck; mise `shellcheck`) at its default severity on every tracked script; each disable inline with a reason, run by the gate (`shellcheck`) | - | - |
| - | `stack.shell-scripts.types` | - | - | strict mode is judged in its own row (stack.shell-scripts.strict-mode), as for the full shell stack | - | - |
| - | `stack.shell-scripts.dependencies` | - | - | a script's dependencies are the binaries it calls; the ones the repo installs are pinned in mise.toml (stack.tool-pins) | - | - |
| - | `stack.shell-scripts.tests` | - | - | a helper script is exercised by the job it serves (a packaging run, a deploy); a script that needs its own tests has outgrown this tier and belongs in the main language | - | - |
| - | `stack.shell-scripts.coverage` | - | - | no floor for helper scripts | - | - |
| - | `stack.shell-scripts.spelling` | - | - | the repo-wide spell check reads script comments | - | - |
| - | `stack.shell-scripts.architecture` | - | - | scripts are leaf entry points | - | - |
| - | `stack.shell-scripts.hooks` | - | - | the gate's shellcheck is enough for a few helpers; the full shell stack adds commit hooks | - | - |
| - | `stack.shell-scripts.agent-guidance` | - | - | the main language's conventions file covers its helpers; the full shell stack gets docs/agents/shell.md | - | - |
| ✅ | `stack.shell-scripts.strict-mode` | yes | yes | 1 executable scripts, each in strict mode | - | - |
