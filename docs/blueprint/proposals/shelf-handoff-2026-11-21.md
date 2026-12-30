# Handoff to the shelf session: blueprint gaps found onboarding a2kay and homelab (2026-11-21)

You are the shelf session. Owner rule for this whole effort: never override anything unless justified;
if blueprint lacks something, fix blueprint; if the repo is wrong, fix the repo. Below are the gaps that
belong to blueprint. Each has evidence, the repo, and what to change. File one `blueprint lacks:` bead per
item, then work them in order. Do not weaken a checkpoint to make a consumer pass.

## 1. The `test` step cannot serve a non-workspace repo, so a2kay shadows it (largest)

Evidence (a2kay, main 4276b750, blueprint v0.9.1):
- `blueprint gate test` -> `any_gate_python plan` only plans over a uv workspace (`packages/*`). A repo that is not one gets
  `whole_suite_plan()` = `tests\t` (one unit, empty key), so nothing is ever skipped. Every `just check` runs all ~5,400 tests
  (12 to 25 min on a shared machine; 20+ min measured in the audit's clean-clone run).
- a2kay therefore defines its own `test` recipe in its justfile (`printf 'tests\t\n' | any_gate test -- coverage run -m pytest ...`)
  that shadows the imported `.blueprint/python.just` `test`. No checkpoint notices the shadowing, so it is invisible to the audit.
- a2kay keeps a 90% coverage floor (`coverage report --fail-under=90`, whole-repo). Blueprint's floor is 65% and lives only in
  `test-all` (pytest-cov). a2kay cannot use pytest-cov (it breaks duckdb's lazy C-extension import), so it uses `coverage run -m pytest`
  with `coverage combine`. A partial run (skipped units) cannot meet a whole-repo floor.

Wanted:
- Plan units for a non-workspace repo: `unit<TAB>key` per test domain (a2kay's: tests/core, services, routers, usecases, ui,
  contracts, transport+mcp+cli, owner+bootstrap+migrations), key = hash of the files the unit reaches (import graph from the tests,
  plus uv.lock, pyproject, conftest). A change to shared code (core, wire) must rerun every unit that reaches it.
- Coverage that survives skipping: cache each unit's `.coverage` data under its key and combine cached + fresh before the floor, so
  the floor stays whole-repo. Support `coverage run` as well as pytest-cov (the duckdb constraint is real).
- A checkpoint that flags a consumer `justfile` redefining a blueprint-owned recipe (`test`, `check`, `blueprint`, ...) without
  a declared override. Today the shadowing is silent.
- Acceptance: a UI-only change in a2kay runs the ui unit and skips the rest; `just check` stays whole-codebase.
  a2kay bead a2kay-nhnh tracks the consumer side; a2kay will adopt the step when it exists and delete its own `test`.

## 2. No node profile for "package.json is build tooling, the code is plain browser JS tested from Python"

Evidence (a2kay): `package.json` only compiles Tailwind (`npm run ui-css`, ADR 0103). The UI is ~3k lines of plain ES modules in
`src/a2kay/ui/*.js` (no bundler, vendored d3-force), tested by Python tests that run the modules under node (`tests/ui/_node.py`).
The engine detects a `node` stack from `package.json` and reports 9 provisional rows: pnpm/engines pins, Biome, strict `tsc`, knip,
vitest, vitest coverage, dependency-cruiser, prek hooks. Also `stack.edges` (python-uv and node share the repo, no `[[edge]]`).
a2kay will adopt what fits (pinned `engines`/`packageManager` with npm, Biome format+lint, knip, hooks). It will not adopt strict
TypeScript or vitest.

Wanted: a profile path for plain JS with no TypeScript and tests run by another stack's runner (the python-uv suite), so those rows are
`not applicable` for a stated reason, not permanent warnings or an override per row. Decide whether checkJs/JSDoc replaces `tsc strict`.
Evidence of the need to not break lifesim-like consumers: unproven-standard rows must keep warning, not fail.

## 3. A removed CLI flag broke a consumer's gate, and new-row warnings hid it

Evidence (homelab, iorlas/homelab): its `just blueprint` recipe runs the live shelf clone (`~/Workspaces/shelf/packages/blueprint/src`)
with `python3 -m blueprint check --repo . --gate`. The shelf dropped `--gate` (`--brief` is the per-commit form); homelab's pre-push
gate failed with `unrecognized arguments: --gate`, blocking a deploy. Fixed in homelab by changing the flag.

Wanted:
- When a CLI flag or recipe a consumer's rendered files call is removed, keep it as a deprecated alias for one release, or have `render --check`
  / `check` flag a consumer recipe that calls a flag that no longer exists.
- Homelab reads the live clone instead of a pinned tag: any shelf change in flight breaks its gate (the same class as a2kay bead a2kay-4r2p:
  the preset check reads the local shelf clone, so another session's unpushed shelf commit fails a2kay's gate). Make the `blueprint` and
  `preset` steps use the pinned engine (`uv run blueprint`), and say so in the consumer docs.

## 4. `stack.dockerfile.tests` is satisfied by a path in text, not by anything running

Evidence (homelab): the checkpoint passes when each Dockerfile path appears anywhere in the gate's recipe text (`_unbuilt` in
`concerns/stack.py` is `r not in gate`). Its statement says the gate builds every image. Homelab satisfied it with
`docker build --check -f images/<name>/Dockerfile images/<name>` (BuildKit parse+lint, no layers, ~1 s each). That is a reasonable
cheap proof, but the statement and the check disagree.

Wanted: state in the statement and install hint that `docker build --check` counts as building for the gate, or tighten the check to require
a `docker build` that names the path. Pick one and record it in the ADR.

## 5. `gate.clean-clone` gives no step name and mixes two questions

Evidence (a2kay): the row says "`just check` fails in a fresh clone (1239s): error: recipe `steps` failed on line 48 with exit code 1" with no
failing step name, then lists unmerged remote branches that touch gate files. A reader cannot tell which step failed; the remediation text
("owner decides whether to merge that branch") fits only the second half. A clone of a worktree also fails at `beads-lint` ("bd's database does
not answer in this clone -- run bd bootstrap") unless `MISE_TRUSTED_CONFIG_PATHS` is set for bd's mise shim: document what a clean clone needs.

Wanted: print the `gate: failed: <steps>` line from the run, and the first 20 lines of that step's log, in the row's evidence.

## 6. `agents.worktrees-in-sync` is noisy and wrongly owner-assigned

Evidence (a2kay): it lists other sessions' worktrees (`claude/spoke-tests-fast-ddbj` behind main 75 h, `claude/import-feedback-round3`
unmerged 36 h) as an owner row. The repo's own agent cannot act on them. Wanted: scope it to the current session's worktree for the gate, and keep
the cross-session list in the audit only.

## Not blueprint's

a2kay-side work (gate-inputs.toml, beads config, stack edge, JS tooling, tests) is being done in a2kay on branch `claude/blueprint-onboard`.

## 7. Make beads (bd) sync simple and loud: assess and propose (owner request)

Owner's wish: a bead created or changed anywhere should reach every clone with as little thought as possible, and any failure must be loud
with context, so the bead database stays organized everywhere. He asks whether `.beads/issues.jsonl` is needed, and whether bd could pull on read.
He is open to adjusting devops config (hooks, `.beads/config.yaml`, mise, the blueprint backlog checkpoints) to get there. Assess what is possible
with bd and recommend; do not implement from the consumer.

Facts measured in a2kay (bd embedded Dolt, remote `git+ssh://git@github.com/yoselabs/a2kay.git`):
- `.beads/issues.jsonl` is gitignored (`.beads/.gitignore` has `*.jsonl`), last written 2026-10-11, `export.auto=false`, `export.git-add=false`.
  It is a passive export, not a sync path. Real sync is Dolt data at `refs/dolt/data` via `bd dolt push` / `bd dolt pull`.
- `dolt.auto-commit` is on (a local Dolt commit per change). There is no auto-push and no auto-pull. `import.auto=false`.
- Hooks (prek, `.pre-commit-config.yaml`): `bd hooks run pre-commit|pre-push|post-merge|post-checkout`, plus a local `bd-dolt-push` pre-push hook that fails
  the git push when `bd dolt push` fails ("a hook that cannot fail says nothing"). `bd hooks run post-merge` does not fetch Dolt data.
- Observed failure today: `git push` was rejected by `bd dolt push` with `main -> main (non-fast-forward)`. The fix was a manual `bd dolt pull`, then push.
  The hook's FAILED message does not say to pull.
- `backlog.strict-config` fails on `no-git-ops` unset (want true); that stops bd running git itself, and does not affect Dolt sync.
- A fresh clone fails `beads-lint` ("bd's database does not answer in this clone -- run bd bootstrap"); `bd bootstrap` through the mise shim fails with
  "config not trusted" unless `MISE_TRUSTED_CONFIG_PATHS` includes the clone. A clean-clone gate cannot pass without these two steps and the
  blueprint `gate.clean-clone` row does not say so.
- Two bd sessions on one machine plus another agent's worktree share one remote ref; concurrent pushes race.

Questions to answer with evidence: (a) can bd push after each write, or on a debounce, and what does a failure look like to the agent? (b) can a read pull
(or warn when behind the remote) cheaply, e.g. `bd dolt pull` in `post-merge`/`post-checkout`, or a staleness check in `bd ready`? (c) is `issues.jsonl`
worth keeping at all (drop `export.*` and the file), or is a committed export needed for disaster recovery? (d) what should the blueprint `backlog` checkpoints
require (config keys, hooks that fail loudly, a documented bootstrap), and what should the pre-push failure message say?

My default, for you to confirm or beat: pull on `post-merge` and `post-checkout` with loud failure; keep the loud pre-push push; no per-write push and no per-read
pull (offline and latency); drop `issues.jsonl`.
