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

## §3. The shelf — shared micro-software you consume

a2kay consumes **the shelf** (`github.com/yoselabs/shelf`) — the shared home of small, ownable,
contract-guaranteed software pieces (`anyllm`, `anyembed`, `convert-md`, `git-porcelain`, …), pinned
in `pyproject.toml` by git tag. It is a first-class part of how you build here, not an afterthought.
Read the shelf's `AGENTS.md` + `constitution.md` before contributing to it.

- **Reach for the shelf first.** Before hand-rolling a helper, wrapper, or any substrate glue, check the
  shelf (its `glossary.md` + `packages/`). If a piece already covers the need, depend on it (git+tag)
  and write less code. (This is broader than §2's local primitive shelf: that ledger is for a2kay's own
  in-repo primitives; the shelf is the shared, cross-project repo.)
- **Adopt only if it WINS.** Take a shelf piece only when it is DEEP (hides real complexity), STABLE
  (settled API), and lighter than what you'd write. Otherwise duplicate locally — duplication beats the
  wrong abstraction. Never adopt a shallow or churning piece just to reuse.
- **Contribute back.** When you write substrate a2kay no longer wants to care about — and a second
  consumer would want it — promote it to the shelf (promotion-not-publication: it graduates when a 2nd
  consumer pulls it). Improving a shelf piece improves every consumer.
- **Consider it every time** you create something new or fix a quirk: is this the product, or substrate
  the shelf should own? Prefer small, ownable pieces. Make micro-software.

### How to interact — the mechanics

- **Consume — git + tag, never a committed path.** Pin each piece in `pyproject.toml`
  `[tool.uv.sources]`; `uv.lock` records the exact commit so a2kay builds anywhere.
  ```toml
  anyllm = { git = "https://github.com/yoselabs/shelf", subdirectory = "packages/anyllm", tag = "anyllm-v0.1.0" }
  ```
  **Upgrade** = point at a newer tag, then `uv lock`. Old tags are never deleted, so pulling a new
  version is always opt-in — a shelf change can never silently break a2kay. Canonical consume steps +
  the directive live in the shelf's `docs/consuming-the-shelf.md`.

- **Co-develop locally — uncommitted path override only.** To edit a shelf package and a2kay in one
  loop, override the source to a local path **without committing it**, then revert to the tag before
  you commit. Never commit a `{ path = … }` source — it ties a2kay to one filesystem. (The exact
  override ergonomics are still being finalized; see the shelf's `CLAUDE.md` → "Still open".)

- **Contribute back — promote, don't fork.** When a2kay writes substrate a *second* consumer would want
  (Article VII; rule-of-three), graduate it instead of keeping a private copy:
  1. Extract it behind a stable capability into `packages/<name>/` in the shelf, with its boundary test
     (the piece must not import any consumer app) and a contract born `candidate` (inert until earned).
  2. Cut a namespaced tag `<name>-vX.Y.Z` in the shelf and push.
  3. Repoint a2kay: add the git+tag source, delete the in-repo copy, keep the tests green.
  4. A breaking change ships its migration in the *same* change; never delete an old tag.

  The four entry paths (new · build-with-shelf-in-mind · promote-existing · wrap-OSS) and the judgment
  layer live in the shelf mission `docs/missions/onboarding-new-micro-software.md` (runbook forthcoming),
  gated by constitution Articles V–VIII.
