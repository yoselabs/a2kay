<!-- rendered by `blueprint gate render` sha256=6efa70e8f6f34fce: never edit -->
# Python conventions

Stack: python-uv. Gate: `just check`. One tool per role, strictest preset; always `uv run <tool>`, never a global interpreter or `pip`.

| role | tool | run by |
|---|---|---|
| toolchain | uv | `uv sync` (from `backend/`; `just install` on a fresh clone) |
| formatter | ruff format | `just check` (`lint-changed`) |
| linter | ruff check | `just check` (`lint-changed`); `just lint` over everything |
| types | pyrefly (preset `strict`) | `just typecheck` |
| spelling | codespell | `just check` (`lint-changed`) |
| dependencies | deptry, `uv lock --check` | `just deps` |
| tests | pytest through gate-runner, one unit per domain | `just test` |
| coverage | none | no floor declared: a skipped unit passed on the same input (AGENTS.md §1) |
| architecture | import-linter | `just arch` |
| hooks | prek | `.config/pre-commit-config.yaml` |

Inner loop: `just test tests/usecases` (paths relative to `backend/`; arguments select tests, no gate receipts); one file/test: `just test <path>` / `just test <path>::<name>`, path relative to the Python project directory containing `pyproject.toml`.

## Code rules

- `pathlib` over `os.path`; `from __future__ import annotations`; `X | None`.
- No comments, and no docstrings but those a program reads (tool, schema, CLI). Code that needs explaining gets renamed or rewritten.
- No `print` in library code → return values or log.
- Dependencies injected at the edge; no module-level I/O or global state ([testing.md](testing.md)).
- Every command answers `--help` with usage, changes nothing, refuses an unknown flag (ADR 0025): `parse_args`, never
  `parse_known_args`; keep `add_help`. Each console script has a test running it with `--help`
  (`stack.python-uv.cli-help-tested`). Agents probe with `--help` before use.
- Names: a domain term spelled as in `CONTEXT.md`; test names `test_<behaviour>`, never after a bead.

## Traps

- Mutable default argument → `None`, build inside.
- A test reading `HOME`, env or git config → scrub in `conftest.py`.
- `uv` picks another Python in a fresh worktree → commit `.python-version`.
- A linter or type checker may skip a hidden folder (a worktree under `.claude/`) → pass paths explicitly.
- A dependency added without `uv lock` fails the gate.
