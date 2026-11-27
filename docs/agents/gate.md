# The gate

One command decides done. Humans, agents and hooks all call the same one.

| item | value |
|---|---|
| Command | `just check` |
| Runs | format check, lint, types, spelling, dependency hygiene, tests with coverage, architecture rules, the UI's lint, layering, types and tests, the contract drift check, `just blueprint` (the stack list is in the stack file) |
| Narrowed to the change | per-file linters read the changed files; a step whose `gate-inputs.toml` inputs did not change is skipped; the suite runs the units of `[tool.blueprint.test]` whose key changed |
| Release gate | `just check-all`: every step over everything (`[tool.blueprint.gate] release-gate = true`); opt-in, no hook or agent runs it |
| Passes when | exit 0; a skipped step or unit passed on the same input, and the coverage floor (blueprint default, 65%) stays whole-repo (cached unit coverage is combined) |
| Recipes | the standard ones (`lint`, `format`, `spell`, `deps`, `typecheck`, `test`, `tools`) are blueprint's, rendered into `.blueprint/` by `uv run blueprint gate render`: never edited, never redefined in the justfile (`gate.recipe-shadowing`); a2kay's paths, extra steps, test units and floor are data in `pyproject.toml` |

## Never bypass

| forbidden | do instead |
|---|---|
| `git commit --no-verify`, `git push --no-verify`, `SKIP=<hook>` | Fix the failure. If the check is wrong, change the check in its own reviewed commit |
| Deleting or weakening a test to go green | Fix the code; a test goes only with proof it guards nothing |
| Inline suppression | One scoped config line with a reason |
| "It fails on main too" | Still not done: fix it, or open a bead and tell the owner |

Why: a gate that can be waved through is not a gate. Only the owner may bypass.
## Hooks

prek owns the hooks, from `.pre-commit-config.yaml`. bd never installs its own (`bd init --skip-hooks`;
`bd hooks install` is never run): bd's hooks injected beside another manager's silently stop blocking commits.

| stage | runs | why here |
|---|---|---|
| pre-commit | `bd hooks run pre-commit`, then the stack's fast checks on staged files | Fast: seconds |
| prepare-commit-msg, post-merge, post-checkout | `bd hooks run <event>`; post-merge and post-checkout also `bd sync` (a failure shows, it cannot block) | bd keeps its data in step |
| pre-push | `bd hooks run pre-push`, `bd sync` (pull, conflict check, push with retry; fatal), then `just check` | Heavy checks once per push |

After a clone, in this order, as plain commands (until `mise trust` every mise shim refuses, uv and just included):
`mise trust --yes && mise install --locked` (the exact tools mise.toml pins, from mise.lock; ADR 0024), then
`uv sync --locked`, `bd bootstrap` (the database comes from refs/dolt/data, not from git), then `prek install`.
After a pin bump: `uv run just tools`. Recipe: blueprint's `recipes/pre-commit-config.yaml`; bd hooks come first.

## Local gate only

The owner retired all GitHub Actions pipelines on 2026-11-09 (ADR 0079). Run the full
`uv run just check` locally before publishing, and retain its commit and result in the bead.
The pre-push hook enforces the same gate. No hosted check is required evidence of Done.
Automatic image publishing/deployment and scheduled evals are retired too. Local `just eval`
commands remain separate from the gate; deployment and model runs require their own authorization.

## Adding a check

Plant a violation, see the gate fail, add the check to `just check` (a hook only if it takes seconds), remove the violation, see green.
