# Python conventions

Stack: python-uv. The gate is `just check`; this file is what to know before writing code.

## Tools per role

| role | tool | run by |
|---|---|---|
| toolchain | uv, committed `backend/uv.lock`, declared Python range or `.python-version` | `uv sync` |
| formatter | `ruff format` | `just format` (check in the gate) |
| linter | `ruff check`, the shelf's rule set from `[tool.ruff.lint]` | `just lint` |
| types | pyrefly, `preset = "strict"` | `just typecheck` |
| spelling | codespell | `just spell` |
| dependencies | `uv lock --check` (lock matches pyproject), then deptry (unused, missing, transitive) | `just deps` |
| tests | pytest, strict markers, xdist | `just test` (`uv run pytest -n auto -m "not slow" [path]` while iterating: same suite, no coverage) |
| coverage | coverage.py (`coverage run -m pytest -p no:cov`, then `coverage report --fail-under=90`); the pytest-cov plugin stays off because it breaks duckdb's lazy C-extension import | in `just test` |
| architecture | import-linter, contracts in `[tool.importlinter]` | `just arch`; see [architecture.md](architecture.md) |
| hooks | prek: ruff check and ruff format on staged `.py`, preset drift when `backend/pyproject.toml` is staged | [gate.md](gate.md) |

Why: one tool per role, strictest preset.

## Run

```bash
uv sync                  # environment from the lockfile
just check       # the gate: whole repo, same as CI
uv run pytest path::name # one test while iterating; the gate still decides done
```

Always `uv run <tool>`; never a global interpreter or `pip install`. Add a dependency with
`uv add` (`--dev` for tooling) and commit `backend/uv.lock`.

## Code rules

| rule | why |
|---|---|
| Full type annotations; no `Any` without a one-line reason; no `# type: ignore` without the error code and a reason | Strict types catch what tests do not |
| Suppress a lint rule per path in `backend/pyproject.toml` with a reason, not inline `# noqa` | Inline hides where the rule is weakened |
| `pathlib` over `os.path`; `from __future__ import annotations`; `X \| None` over `Optional` | One style, fewer imports |
| A CLI rejects flags it does not know: `parse_args`, not `parse_known_args`, and keep `--help` (`add_help=True`) | A swallowed `--help` runs the command: `a2kay serve --help` started a server that committed to main (a2kay-1k99, fixed) |
| Every command and subcommand describes itself and each option in `--help`; a verb's description is its whole docstring, the text its MCP tool carries. `backend/tests/test_main_routing.py` walks the tree | `--help` is how an agent discovers the CLI: verbs printed usage only, 13 had no docstring and were missing from the listing, and `a2kay --help` hid `serve`, `init` and the global options (a2kay-f971) |
| Dependencies injected at the edge (parameters, a factory); no module-level I/O or global state | Hermetic tests ([testing.md](testing.md)) |
| Comments say why (units, invariant, workaround with a link), never what; a docstring only states a public contract | The code already says what |
| No `print` in library code; return values or log | Output belongs to the surface |
| Dataclass or small class owns its derived state; do not pass loose dicts around | A dict has no contract |

## Layout and naming

| thing | convention |
|---|---|
| Source | `src/<package>/`, one concept per module |
| Tests | `backend/tests/<mirrored source path>/test_<module>.py`; scenarios in `backend/tests/usecases/` |
| Names | modules and functions `snake_case`, classes `PascalCase`, constants `UPPER_SNAKE`; a domain term spelled as in `CONTEXT.md` |
| Test names | `test_<behaviour>`; never after a bead or fix |

## Traps

- Mutable default arguments: use `None`, build inside.
- A test reading `HOME`, env or git config: scrub in `conftest.py`.
- `uv` choosing a different Python in a fresh worktree: commit `.python-version`.
- pyrefly skips hidden worktree folders; pass paths explicitly if a worktree lives under one.
- A dependency added without `uv lock` fails the gate.
