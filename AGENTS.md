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
- **No real data in the repo — ever.** Fixtures, examples, specs, and docs use
  only anonymous, obviously-fictional stand-ins: never a real person's name, a
  real client/company, or private detail (contracts, salaries, addresses). Prefer
  well-known fictional placeholders (`Robin Vale`, `Acme`, `Fabrikam`,
  `Contoso`, `Zephyr`) or a seeded `faker`; hard-coding is fine as long as it is
  anonymous. Instance ids in tests are neutral (`kay-demo`, not a person). This is
  a hard gate: a2kay is a public repo and a personal knowledge engine — real data
  must not leak through a test scenario or an example. If you catch real data in a
  diff or in history, scrub it (and rewrite history if already committed).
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

### How to interact — resolve the loop

The full mechanics (fetch cadence, adopt gate, nominate-vs-promote, the worktree-isolated promote
procedure, the guarded editable escape hatch) live in **one canonical place that matures over time** —
the shelf's `docs/agent-loop.md`. Resolve it **once per session, lazily** — the first time you consider
adopting or promoting substrate, never at startup:

1. Find the local clone: `$SHELF_HOME` → `../shelf` → `~/Workspaces/shelf`.
2. If absent (greenfield), clone it once: `git clone https://github.com/yoselabs/shelf ~/Workspaces/shelf`.
3. Read `<shelf>/docs/agent-loop.md` and follow it. Load once; cache for the session.

Never hit GitHub to start a session or to write code — only to clone (once) or during an actual
adopt/promote (a lazy `git pull` at that checkpoint). **Never commit a local `path=`/editable shelf
source** — a2kay installs the shelf's pre-commit guard (`no-local-shelf-source`), which blocks it by
construction. Consume/onboard setup: the shelf's `docs/consuming-the-shelf.md`.
