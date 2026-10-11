# Blueprint: stack/dockerfile (Stack-specific)

Written by `blueprint check --write` on 2026-10-11; rewritten on every run.

kind: application · stacks: python-uv (from pyproject.toml, uv.lock), dockerfile (from Dockerfile, scripts/prune/test.Dockerfile), shell-scripts (from packaging/macos/build_app.sh) · surfaces: - · traits: - · tracker: beads · checkpoint set: `6dcec71a7fd7`

engine: shelf `05281ae62` · blueprint 0.1.0

concerns checked: gate, backlog, knowledge, stack, secrets, framework, agents · not run: none · audit-only checkpoints included

| | checkpoint | set up | working | evidence | remediation | fixed by |
|---|---|---|---|---|---|---|
| ✅ | `stack.dockerfile.profile` | yes | yes | provisional profile: formatter: (untested) · linter: hadolint 2.15.1 (hadolint/hadolint; mise `hadolint`, pinned) over every tracked Dockerfile, with a committed .hadolint.yaml. Exit 1 on any warning (the default threshold); seen red on four real files (DL3008 apt pin, DL4006 pipefail, DL3013 pip pin, DL3022 COPY --from a named build context) and on a planted `FROM ubuntu:latest` with a bare `apt-get install` (DL3007, DL3008, DL3014, DL3015). Never `--failure-threshold error`: it passed a file with real warnings · dependencies: (untested) · tests: (untested) · hooks: prek hook per commit on staged Dockerfiles: hadolint; provisional: written, not yet proven in a second repo; dockerfile detected from Dockerfile, scripts/prune/test.Dockerfile | - | - |
| - | `stack.dockerfile.toolchain` | - | - | a Dockerfile has no language version of its own; base images and tool images (`COPY --from=ghcr.io/astral-sh/uv:<ver>`) are pinned in the dependencies row, and a python-uv repo's uv-ci row checks the uv one | - | - |
| 🔒 | `stack.dockerfile.formatter` (blueprint gap) | - | - | no standard yet: no Dockerfile formatter was run; hadolint reports layout rules but does not rewrite | write the dockerfile answer for this role in the shelf's profile | agent |
| ✅ | `stack.dockerfile.linter` | yes | yes | hadolint 2.15.1 (hadolint/hadolint; mise `hadolint`, pinned) over every tracked Dockerfile, with a committed .hadolint.yaml. Exit 1 on any warning (the default threshold); seen red on four real files (DL3008 apt pin, DL4006 pipefail, DL3013 pip pin, DL3022 COPY --from a named build context) and on a planted `FROM ubuntu:latest` with a bare `apt-get install` (DL3007, DL3008, DL3014, DL3015). Never `--failure-threshold error`: it passed a file with real warnings, run by the gate (`hadolint`) | - | - |
| - | `stack.dockerfile.types` | - | - | hadolint's parser is the static check (a syntax error is exit 1); the build itself needs a daemon | - | - |
| 🔒 | `stack.dockerfile.dependencies` (blueprint gap) | - | - | no standard yet: every FROM as `name:tag@sha256:<64 hex>` (hadolint DL3006/DL3007 force a tag, never a digest) was not run as a recipe; consumers today pin tags only (python:<ver>-slim) | write the dockerfile answer for this role in the shelf's profile | agent |
| 🔒 | `stack.dockerfile.tests` (blueprint gap) | - | - | no standard yet: container-structure-test or a build-and-run smoke needs a Docker daemon, absent where this was researched | write the dockerfile answer for this role in the shelf's profile | agent |
| - | `stack.dockerfile.coverage` | - | - | a Dockerfile has no executable lines to cover | - | - |
| - | `stack.dockerfile.spelling` | - | - | the repo-wide spell check (the main stack's spelling row) reads Dockerfile comments; there is nothing Dockerfile-specific to spell | - | - |
| - | `stack.dockerfile.architecture` | - | - | an image has no layers of code to keep apart; multi-stage builds are hadolint's and the build's concern | - | - |
| ✅ | `stack.dockerfile.hooks` | yes | yes | prek hook per commit on staged Dockerfiles: hadolint | - | - |
| - | `stack.dockerfile.agent-guidance` | - | - | the rule ids and the reasons in .hadolint.yaml are the guidance; a convention hadolint cannot carry goes in the main stack's docs/agents file | - | - |
