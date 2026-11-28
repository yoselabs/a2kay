# AGENTS.md — a2kay working agreement

The one instructions file: there is no CLAUDE.md. Design docs live under `docs/`; every change goes through the grill, spec, ticket flow (§2).

**Layout** (shelf ADR 0034): two code bases, each in its own folder, and the root holds only what is repo-wide.
`backend/` is the Python stack (`pyproject.toml`, `uv.lock`, `.python-version`, `src/`, `tests/`, `evals/`, `tools/contract`,
`tools/shipped_kind_history`); `frontend/` is the web UI (plain ES modules, `package.json`, committed `style.css`). The root keeps
`justfile`, `.blueprint/`, `mise.toml`, `gate-inputs.toml`, `blueprint.toml`, `docs/`, `contract/` (the file the two share, ADR 0093),
the deploy files (`Dockerfile`, `compose.yml`) and `tools/owner_install` + `packaging/`. In this file and in `docs/`, a bare `src/`,
`tests/`, `evals/`, `pyproject.toml` or `uv.lock` means the one in `backend/`; `ui/` was renamed `frontend/`. Python commands run from
`backend/` (or `uv run --project backend`); `just` recipes run from anywhere. `just install` sets a fresh clone up, `just build`
makes the one app (the frontend copied into the backend package, then the wheel).

## §1. Definition of Done

A task is **done** only when the full quality gate passes across the **entire
codebase** — not just the files the task touched:

```bash
just check    # beads-lint, then at once: blueprint secrets lint-changed typecheck deps test arch scripts ui-* images generated-contract generated-ui-css
```

`just check` is blueprint's gate (shelf ADR 0033): every step at once, each into its own log, one timing line; no container, no
other mode. It narrows to what the change reaches: a per-file linter reads the changed files, a step whose inputs (`gate-inputs.toml`)
did not change is skipped, and the suite runs the test units whose key changed (`[tool.blueprint.test]` in `backend/pyproject.toml`: one unit
per domain, keyed by the files its tests import and read, so shared code reruns every unit that reaches it). A skipped step or unit
passed on the same input (no coverage is measured, no floor declared), so Done stays whole-codebase.
`just check-all` is the opt-in release gate: every step over everything. Hosted checks are retired (ADR 0079); only the image build and deploy runs hosted (ADR 0094); the full local gate
and push hooks remain mandatory.

While iterating, run pytest directly from `backend/`, without coverage: `uv run pytest -n auto -m "not slow" tests/usecases`,
`uv run pytest -n0 <file>`. It is the inner loop, never the gate: Done is `just check`.
The suite in the gate leaves out one layer (§2): `slow` runs only as `uv run pytest -n auto -m slow`. No test
loads real weights, on any machine (ADR 0067): what a real model embeds or ranks is an eval
(`backend/evals/`, `just eval models`, `just eval retrieval`).

The shelf's gate (resolution 0004 — its `pyproject.toml` IS the linter preset)
plus the rendered `arch` (import-linter). All of it must be green over all of `src/` and
`tests/`:

1. `guard` — no committed local shelf source (`[tool.uv.sources]` `path=`).
2. `preset` — this repo's ruff/pyrefly config still matches the shelf's, or
   declares every difference with its reason in `[tool.shelf-preset]`.
   `blueprint` — the repo's setup still meets the shelf's blueprint (`docs/blueprint/`).
3. `ruff check src tests` — lint, zero errors.
4. `ruff format --check src tests` — every file formatted.
5. `pyrefly check` — types clean.
6. `lint-imports` — the import-layering contracts in `[tool.importlinter]`.
7. `codespell` — typos in code, docstrings, specs and docs.
8. `deps` — `uv.lock` matches `pyproject.toml` (`uv lock --check`), and `deptry`: no
   declared-but-unused or used-but-undeclared dependency.
9. `pytest` — full suite green.

A commit hook runs the fast half of this (ruff over the staged Python, plus the
preset check when `pyproject.toml` is staged). The hook is feedback; **the gate
is the enforcement** — a hook is per-clone and anything claiming `core.hooksPath`
can disable it silently.

**No carve-outs.** "Pre-existing drift", "unrelated file", "that's a separate
change", or "only my files are clean" do **not** satisfy Done. If `just check`
is red for any reason, the task is not finished — fix it in this change. A file
is never exempt because it belongs to "another thing"; the gate is whole-codebase
or it is nothing.

If a dependency bump (e.g. an a2kit upgrade) advances a linter and surfaces
findings anywhere in the tree, clearing them is part of that task's Done, not a
deferral.

## §2. Conventions

- Tests-first (BDD/TDD): write the failing test before the implementation, **at the highest
  level that can observe the behaviour** (ADR 0047). Where it goes is fixed:

  | the behaviour is… | the test is… | it goes in |
  |---|---|---|
  | something an actor does or sees: an agent over MCP, the owner at the CLI/daemon, a job | a Gherkin scenario written from `tests/usecases/STEPS.md` | `tests/usecases/<domain>/<goal>.feature`. The domain is the one `tests/usecases/README.md` maps the first `@spec:` tag to. |
  | one function's logic, or a single-call rule (an enum refused, a parser edge) | a plain pytest unit test | `tests/<src path>/test_<module>.py`, mirroring `src/a2kay/<src path>/<module>.py` |
  | a shelf package's own contract | that package's tests | the shelf repo, never a2kay. a2kay only checks it is wired in, with one scenario. |

  Before adding any test, find the existing goal's `.feature` or the module's `test_<module>.py`
  and extend it. A new file needs a new goal or a new module. Never name a test file after a
  change, bead or fix. A new step phrase goes into `STEPS.md` with two uses.
- **A test over 3.5 s is a defect** (owner, 2026-10-11). Measure with `--durations` in the
  container. Fix its structure first, or fake what it waits on: models (always fake, a child
  a2kay included — `A2KAY_FAKE_MODELS`, set by `tests/conftest.py`),
  child processes (a unit test starts no a2kay process: run the CLI in-process with
  `tests/_cli.py`; a process boundary under test is a use-case scenario), sleeps and timeouts
  (an event, a short window, an injected clock). Only a test that is long for a reason it cannot
  fake gets `@pytest.mark.slow` (or `@slow`) **with that reason next to it**; `uv run pytest -m slow`
  runs those, outside the gate. Real models run only in the evals (`evals/`,
  `just eval`; see `evals/README.md`), never in `just check` or CI (ADR 0067).
- A workflow bug's regression test is a scenario in its goal's feature, tagged `@bug:<bead>`,
  and it covers the sibling paths: every verb that takes the broken input, not only the one
  that broke.
- a2kay verbs are `async def`; the suite drives them with `asyncio.run` (no
  pytest-asyncio).
- Changes go through Matt Pocock's flow (ADR 0048): `grill-with-docs` (sharpen the idea
  against `CONTEXT.md` and the ADRs, updating them) → `to-spec` (the spec goes into the epic
  bead's description, label `ready-for-agent`) → `to-tickets` (child beads under the epic) →
  implement tests-first, one ticket per commit. Behaviour truth is the `.feature` files and
  the unit tests; there are no separate spec documents.
- The real vault (`~/Documents/Knowledge`) is **read-only** in any check; tests
  use throwaway vaults under `tmp_path`.
- **No broken refs in the knowledge base.** After any migration or authoring batch, run a full reindex and
  `a2kay graph validate_vault` (CLI only, not on MCP), and drive `broken_refs` to 0 before calling the batch done:
  fix the anchor, create the target, or write an illustrative `[[...]]` in prose as code. A free-text citation is a
  `source` entity or a plain markdown link, never a bare `[[...]]`. Zero is the bar, but today it is a process rule:
  the engine only reports a dangling mention, it never refuses one.
- **No real data in the repo — ever.** Fixtures, examples, specs, and docs use
  only anonymous, obviously-fictional stand-ins: never a real person's name, a
  real client/company, or private detail (contracts, salaries, addresses). Prefer
  well-known fictional placeholders (`Robin Vale`, `Acme`, `Fabrikam`,
  `Contoso`, `Zephyr`) or a seeded `faker`; hard-coding is fine as long as it is
  anonymous. Instance ids in tests are neutral (`kay-demo`, not a person). This is
  a hard gate: a2kay is written to be published (the GitHub repo is private today, so CI reads it with the job token) and is a personal knowledge engine — real data
  must not leak through a test scenario or an example. If you catch real data in a
  diff or in history, scrub it (and rewrite history if already committed).
- Before hand-rolling a private helper, grep the primitive shelf
  (`docs/design/primitive-shelf.md`): if the pattern is already listed, increment
  its sighting count instead of writing a second copy (rule of three).

The six below are code rules, not process. Each is written down because the linter
that would have caught it is deliberately off, or because no linter expresses it —
so it is on you. Each names the defect that put it here.

- **One notion of absence per value.** If `x or default` picks a value, every guard
  and call downstream must test absence the same way: `or` treats `""`, `0` and `[]`
  as missing, `is None` does not. Mixing the two put an empty string into a relation
  target (the former migration writer) and let a file path and its URI disagree
  (`routers/entity.py`). Normalize **once**, at the verb — that is where the MCP
  signature forces the `| None` — and give the helpers below it a plain `dict`/`list`
  so there is nothing left to re-normalize and nothing that can drift.
  `implicit-bool` is off by decision (`pyproject.toml`), so nothing checks this for
  you; re-scan with `uv run pyrefly check --error implicit-bool` if the code moves.
  The predicate itself is `lean_wire.is_empty`, shared with the shelf's write side —
  `None`/`""`/`[]`/`{}` are absent, `0` and `False` are present values that happen to
  be falsy. One notion has to hold on both sides of the boundary or it is not one.
- **A returned handle is part of the contract.** An unsubscribe callable, a return
  code, a did-anything-change flag — dropping one is a bug, not a style choice.
  `ChangeEventBus.subscribe` had its unsubscribe discarded, so every service restart
  left another handler on the bus; `owner_login_item.install` discarded a `launchctl`
  return code and reported a refused install as a success. `unused-call-result` is
  off too (141 of its 143 findings are `parser.add_argument`), so this one is also
  yours to hold.
- **Two backends behind one surface return the same types.** A job's `ctx` drives the
  routers in-process under `admin run_job` and funnels over the spoke under `serve`;
  `run(ctx)` is written once and must work either way. The `Page`-returning verb was
  left out of the rehydration map on the stated grounds that a `Page` "carries no
  attribute contract a job relies on" — two bundled jobs read `.items`, which over the
  spoke is `dict.items`, the bound method, and not iterable. A comment asserting that nobody
  depends on a difference is not a test: pin the contract in
  `tests/services/jobs/test_loopback_ctx.py`.
- **A reader over source accepts every spelling the language allows.** The job
  manifest parser matched `ast.Assign` only, so annotating `__a2kay_job__` as
  `dict[str, Any]` — an `ast.AnnAssign` — would have made every job in the directory
  silently undiscoverable. When you parse a construct, handle each form it has.
- **A model is a codec.** Before hand-writing serialization, name what the library
  already guarantees. Pydantic expresses wire aliases (`Field(alias=...)`), key order
  (declaration order), scalar conversion (`model_dump(mode="json")`), lenient reading
  (`field_validator(mode="before")`) and a derived shape (`model_serializer`) — so
  where it can state the shape, **the model IS the codec and the helper must not
  exist**. `ontology_store._to_yaml`/`_from_yaml` restated what `core/schema.py`
  already declared, and the two had already drifted: an unknown key raised `TypeError`
  on the way in, and a flag was dropped on the way out under an omit-falsy rule
  nothing else used. Where the library genuinely cannot — writing a model back into a
  YAML document without deleting its author's comments — that gap is **shelf
  substrate, not a local helper**: capitalize it (`yaml-merge`), then consume it.
  The exception worth naming: a projection to a *different* contract for a *different*
  reader is not a codec. `routers/ontology._describe` stays hand-written because the
  shape it builds is deliberately not the file's.
- **Each layer returns the abstraction built for its own consumers.** Not the one it
  happens to hold. `EntityStore` holds a `frontmatter_io.Document` — that is
  `frontmatter_io`'s abstraction, and it carries ruamel comment attachments a pydantic
  model cannot — and returns an `Entity`, which is the domain's. The read enrichers used
  to take `type_`, `id_`, `uri` and a `Document` as four loose arguments, which is an
  entity spelled out one field at a time; they now take one `Entity`.
  This is what makes a layer worth having: a caller learns the abstraction, not the
  storage. It is also the test for whether a boundary is real — if a module returns the
  thing it was handed, nothing happens at that boundary and the module is a pass-through.
  The corollary above still holds: a projection to a *different* contract for a
  *different* reader is not a codec, and `EntityRead` on the wire is not `Entity`.

## §3. The shelf — shared micro-software you consume

a2kay consumes **the shelf** (`github.com/yoselabs/shelf`) — the shared home of small, ownable,
contract-guaranteed software pieces (`anyllm`, `anyembed`, `convert-md`, `git-porcelain`, …), pinned
in `pyproject.toml` by git tag. It is a first-class part of how you build here, not an afterthought.
Read the shelf's `AGENTS.md` + `constitution.md` before contributing to it.

- **Reach for the shelf first.** Before hand-rolling a helper, wrapper, or any substrate glue, check the
  shelf (its `glossary.md` + `packages/`). If a piece already covers the need, depend on it (git+tag)
  and write less code. (This is broader than §2's local primitive shelf: that ledger is for a2kay's own
  in-repo primitives; the shelf is the shared, cross-project repo. **The two carry different bars, and
  conflating them is a real mistake** — `docs/design/primitive-shelf.md` runs the rule of three before
  extracting *locally*; the shelf promotes in the moment, with no second consumer.)
- **Adopt only if it WINS.** Take a shelf piece only when it is DEEP (hides real complexity), STABLE
  (settled API), and lighter than what you'd write. Otherwise duplicate locally — duplication beats the
  wrong abstraction. Never adopt a shallow or churning piece just to reuse.
- **Promote aggressively — the opposite posture from adopt.** The moment you write a generic helper, a
  pattern plus its safety wrapper, or an abstraction over an awkward stdlib API, home it in the shelf
  **then**. A self-assessed "this feels reusable" is enough; **no second consumer is required**
  (constitution Article VII, resolution 0006). Two guards, not a gate: it must be **shape-proven, not
  shape-guessed** — the consumer may be future, the interface may not be invented — and it is answerable
  at reconciliation. Aggressive promote plus conservative adopt is what makes the pair self-correcting.
- **At a seam there are four directions, not one verdict.** **Adopt** (a piece fits as-is), **evolve**
  (a piece almost fits — grow its contract to serve both; one evolving piece beats two similar ones),
  **promote** (nothing covers it), **duplicate/skip** (evolving would distort the piece, or yours is too
  niche). A sharp edge is normally a *feature of* a capability piece, never a piece of its own.
- **Three things fire this, not one.** Substrate glue you are about to write; a bug whose root cause
  was a *dependency's* behaviour (a sharp edge); and — the quiet one nothing used to catch — a
  dependency that was **correct and merely verbose**, where you wrote the expression and thought
  *"why isn't this a method?"* (shelf resolution 0015). "Stop caring about X" includes how much you
  must type to use X. On that third trigger: extract the **thing** the domain has — a type the
  consumer holds, owning its lazy reading and its derived values — not a drawer of functions over
  the library's own type; **wrap, don't inherit**; and name it `any-<domain>` (`any-markdown`),
  never `<lib>-extra`. One library underneath earns the `any-` prefix as well as five; fusing two to
  take the better half of each is a `composite`.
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

<!-- BEGIN SHELF RESOLVER BLOCK — managed by shelf's onboarding; safe to re-run -->
### The shelf — shared micro-software you consume

This project consumes **the shelf** (`github.com/yoselabs/shelf`) — shared, ownable,
contract-guaranteed software pieces, pinned in `pyproject.toml` by git tag. Reach for it before
hand-rolling substrate; adopt only if **DEEP · STABLE · WINS**; contribute back by *promotion*.

**Three things fire the loop**, not one: substrate glue you are about to write; a bug whose root
cause was a *dependency's* behaviour; and — the quiet one — a dependency that worked fine and was
merely **verbose**, where you wrote an expression and thought "why isn't this a method?". "Stop
caring about X" includes how much you must type to use X. Promote the **thing** a domain has (a type
the consumer holds), name it `any-<domain>`, never `<lib>-extra`.

**Full behaviour = the shelf loop.** Resolve it **once per session, lazily** — the first time you
consider adopting or promoting substrate, never at startup:

1. Find the local clone: `$SHELF_HOME` → `../shelf` → `~/Workspaces/shelf`.
2. If absent (greenfield), clone it once: `git clone https://github.com/yoselabs/shelf ~/Workspaces/shelf`.
3. Read `<shelf>/docs/agent-loop.md` and follow it. Load once; cache for the session.

Never hit GitHub to start a session or to write code — only to clone (once) or during an actual
adopt/promote (a lazy `git pull` at that checkpoint). Never commit a local `path=`/editable shelf
source (the commit guard blocks it).
<!-- END SHELF RESOLVER BLOCK -->
<!-- BEGIN BEADS INTEGRATION v:1 profile:minimal hash:970c3bf2 -->
## Beads Issue Tracker

This project uses **bd (beads)** for issue tracking. Run `bd prime` to see full workflow context and commands.

### Quick Reference

```bash
bd ready              # Find available work
bd show <id>          # View issue details
bd update <id> --claim  # Claim work
bd close <id>         # Complete work
```

### Rules

- Use `bd` for ALL task tracking — do NOT use TodoWrite, TaskCreate, or markdown TODO lists
- Run `bd prime` for detailed command reference and session close protocol
- Use `bd remember` for persistent knowledge — do NOT use MEMORY.md files

**Architecture in one line:** issues live in a local Dolt DB; sync uses `refs/dolt/data` on your git remote; `.beads/issues.jsonl` is a passive export. See https://github.com/gastownhall/beads/blob/main/docs/SYNC_CONCEPTS.md for details and anti-patterns.

## Agent Context Profiles

The managed Beads block is task-tracking guidance, not permission to override repository, user, or orchestrator instructions.

- **Conservative (default)**: Use `bd` for task tracking. Do not run git commits, git pushes, or Dolt remote sync unless explicitly asked. At handoff, report changed files, validation, and suggested next commands.
- **Minimal**: Keep tool instruction files as pointers to `bd prime`; use the same conservative git policy unless active instructions say otherwise.
- **Team-maintainer**: Only when the repository explicitly opts in, agents may close beads, run quality gates, commit, and push as part of session close. A current "do not commit" or "do not push" instruction still wins.

## Session Completion

This protocol applies when ending a Beads implementation workflow. It is subordinate to explicit user, repository, and orchestrator instructions.

1. **File issues for remaining work** - Create beads for anything that needs follow-up
2. **Run quality gates** (if code changed) - Tests, linters, builds
3. **Update issue status** - Close finished work, update in-progress items
4. **Handle git/sync by active profile**:
   ```bash
   # Conservative/minimal/default: report status and proposed commands; wait for approval.
   git status

   # Team-maintainer opt-in only, unless current instructions forbid it:
   git pull --rebase
   bd dolt push
   git push
   git status
   ```
5. **Hand off** - Summarize changes, validation, issue status, and any blocked sync/commit/push step

**Critical rules:**
- Explicit user or orchestrator instructions override this Beads block.
- Do not commit or push without clear authority from the active profile or the current user request.
- If a required sync or push is blocked, stop and report the exact command and error.
<!-- END BEADS INTEGRATION -->

<!-- BEGIN BEADS CODEX SETUP: generated by bd setup codex -->
## Beads Issue Tracker

Use Beads (`bd`) for durable task tracking in repositories that include it. Use the `beads` skill at `.agents/skills/beads/SKILL.md` (project install) or `~/.agents/skills/beads/SKILL.md` (global install) for Beads workflow guidance, then use the `bd` CLI for issue operations.

### Quick Reference

```bash
bd ready                # Find available work
bd show <id>            # View issue details
bd update <id> --claim  # Claim work
bd close <id>           # Complete work
bd prime                # Refresh Beads context
```

### Rules

- Use `bd` for all task tracking; do not create markdown TODO lists.
- Run `bd prime` when Beads context is missing or stale. Codex 0.129.0+ can load Beads context automatically through native hooks; use `/hooks` to inspect or toggle them.
- Keep persistent project memory in Beads via `bd remember`; do not create ad hoc memory files.

**Architecture in one line:** issues live in a local Dolt DB; sync uses `refs/dolt/data` on your git remote; `.beads/issues.jsonl` is a passive export. See https://github.com/gastownhall/beads/blob/main/docs/SYNC_CONCEPTS.md for details and anti-patterns.
<!-- END BEADS CODEX SETUP -->

## Agent skills

### Issue tracker

Beads (`bd`) — the repo's own tracker. GitHub Issues are not used for task tracking. See `docs/agents/issue-tracker.md`.

### Domain docs

Single-context: `CONTEXT.md` carries the vocabulary, `docs/adr/` the decisions, the use-case features and unit tests the behavior. See `docs/agents/domain.md`.

<!-- blueprint:begin -->
## Working agreement (managed by blueprint; do not edit between the markers)

Done = the bead's scenarios green and `just check` green. Never `--no-verify`. Commit only on the owner's yes.
Read a file below when its trigger applies, not before.

| file | read when |
|---|---|
| [docs/agents/constitution.md](docs/agents/constitution.md) | before changing anything: how work is done here |
| [docs/agents/working-with-agents.md](docs/agents/working-with-agents.md) | at session start and handoff: loop, rules, survey |
| [docs/agents/gate.md](docs/agents/gate.md) | when a check fails, or you add one or touch hooks |
| [docs/agents/testing.md](docs/agents/testing.md) | before writing or changing any test |
| [docs/agents/architecture.md](docs/agents/architecture.md) | before adding a module, dependency or layer |
| [docs/agents/health.md](docs/agents/health.md) | before planning a bead: the trends that say slicing is failing |
| [docs/agents/issue-tracker.md](docs/agents/issue-tracker.md) | before creating, claiming or closing work (`bd`) |
| [docs/agents/domain.md](docs/agents/domain.md) | before naming a concept or recording a decision; index: `docs/adr/INDEX.md` |
| [docs/agents/python.md](docs/agents/python.md) | before writing or changing python code |
| [docs/agents/compose.md](docs/agents/compose.md) | before writing or changing compose code |
| [docs/agents/mcp.md](docs/agents/mcp.md) | before writing or changing mcp code |

Run `/blueprint` to audit this repo's setup; it changes nothing until the owner says yes.
<!-- blueprint:end -->
