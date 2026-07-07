# AGENTS.md — a2kay working agreement

## §1. Definition of Done

A task is **done** only when the full quality gate passes across the **entire
codebase** — not just the files the task touched:

```bash
make check    # ruff check + ruff format --check + ty + a2lint + pytest
```

All five must be green over all of `src/` and `tests/`:

1. `ruff check src tests` — lint, zero errors.
2. `ruff format --check src tests` — every file formatted.
3. `ty check src` — types clean.
4. `a2lint` — a2kit's architectural lint (static + rego + runtime).
5. `pytest` — full suite green.

**No carve-outs.** "Pre-existing drift", "unrelated file", "that's a separate
change", or "only my files are clean" do **not** satisfy Done. If `make check`
is red for any reason, the task is not finished — fix it in this change. A file
is never exempt because it belongs to "another thing"; the gate is whole-codebase
or it is nothing.

If a dependency bump (e.g. an a2kit upgrade) advances a linter and surfaces
findings anywhere in the tree, clearing them is part of that task's Done, not a
deferral.

## §2. Conventions

- Tests-first (BDD/TDD): write the failing test (a spec scenario maps to a test)
  before the implementation.
- a2kay verbs are `async def`; the suite drives them with `asyncio.run` (no
  pytest-asyncio).
- Changes go through OpenSpec (`openspec/changes/<name>/`): proposal → design +
  specs → tasks → apply → archive. `openspec validate <name> --strict` is part of
  a change's Done.
- The real vault (`~/Documents/Knowledge`) is **read-only** in any check; tests
  use throwaway vaults under `tmp_path`.
- Before hand-rolling a private helper, grep the primitive shelf
  (`docs/design/primitive-shelf.md`): if the pattern is already listed, increment
  its sighting count instead of writing a second copy (rule of three).
