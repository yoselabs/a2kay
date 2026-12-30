# AGENTS.md — a2kay working agreement

The one instructions file: there is no CLAUDE.md. Design docs live under `docs/`; every change goes through the grill, spec, ticket flow (§2).

**Layout** (shelf ADR 0034): two code bases, each in its own folder, and the root holds only what is repo-wide.
`backend/` is the Python stack (`pyproject.toml`, `uv.lock`, `.python-version`, `src/`, `tests/`, `src/evals/`, `tools/contract`,
`tools/shipped_kind_history`); `frontend/` is the web UI (a React app built by Vite, `package.json`, its build committed in `frontend/dist/`, ADR 0098; `src/` is `areas/`, `shared/`, `app/`, ADR 0099; the CSS is utilities and shadcn on the theme tokens in `src/shared/styles/theme.css`: no area css, no css file beyond `index.css`, `theme.css`, `base.css`; the page `/ui/kit` shows them all). The root keeps
`justfile`, `.config/` (tool config, ADR 0035), `blueprint.toml`, `docs/`, `contract/` (the file the two share, ADR 0093),
`deploy/` (`Dockerfile`, `compose.yml`) and `tools/owner_install`. In this file and in `docs/`, a bare `src/`,
`tests/`, `src/evals/`, `pyproject.toml` or `uv.lock` means the one in `backend/`; `ui/` was renamed `frontend/`. Python commands run from
`backend/` (or `uv run --project backend`); `just` recipes run from anywhere. `just install` sets a fresh clone up, `just build`
makes the one app (the frontend copied into the backend package, then the wheel).

## §1. Definition of Done

A task is **done** only when the full quality gate passes across the **entire
codebase** — not just the files the task touched:

```bash
just check    # beads-lint, then at once: blueprint secrets lint-changed typecheck deps test arch scripts ui-* images generated-contract generated-ui-api-types
```

`just check` is blueprint's gate (shelf ADR 0033): every step at once, each into its own log, one timing line; no container, no
other mode. It narrows to what the change reaches: a per-file linter reads the changed files, a step whose inputs (`.config/gate-inputs.toml`)
did not change is skipped, and the suite runs the test units whose key changed (`[tool.blueprint.test]` in `backend/pyproject.toml`: one unit
per domain, keyed by the files its tests import and read, so shared code reruns every unit that reaches it). A skipped step or unit
passed on the same input (no coverage is measured, no floor declared), so Done stays whole-codebase.
`just check-all` is the opt-in release gate: every step over everything. Hosted checks are retired (ADR 0079); only the image build and deploy runs hosted (ADR 0094); the full local gate
and push hooks remain mandatory.

While iterating, run pytest directly from `backend/`, without coverage: `uv run pytest -n auto -m "not slow" tests/usecases`,
`uv run pytest -n0 <file>`. It is the inner loop, never the gate: Done is `just check`.
The suite in the gate leaves out one layer (§2): `slow` runs only as `uv run pytest -n auto -m slow`. No test
loads real weights, on any machine (ADR 0067): what a real model embeds or ranks is an eval
(`backend/src/evals/`, `just eval models`, `just eval retrieval`).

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
  runs those, outside the gate. Real models run only in the evals (`src/evals/`,
  `just eval`; see `src/evals/README.md`), never in `just check` or CI (ADR 0067).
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
  exist**. `ontology_store._to_yaml`/`_from_yaml` restated what `core/schema/`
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
contract-guaranteed software pieces (`any-llm`, `anyembed`, `convert-md`, `git-porcelain`, …), pinned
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

## Repo additions to docs/agents

`docs/agents/*.md` is rendered by `blueprint gate render` from `[agents]` in `.config/blueprint.toml`; never edit those files.
What a2kay adds to each lives here, under the file's name. Read a part when its file's trigger applies.

### constitution.md: articles 11-13

| | | |
|---|---|---|
| 11 | **Core is greenfield: no backward compatibility.** No shim, fallback, lenient reader for a retired shape, alias for an old name, or error aimed at old vaults in `backend/src/a2kay`. A design change is made everywhere at once. Converting an old vault is a migration in an isolated package that core never imports (an import-linter contract); it may ship in the same binary. | The `k` plugin, a compatibility layer for one K-era vault, shipped in the product and kept the owner's vault non-native (2026-10) |
| 12 | **The owner's vault is a native a2kay vault.** It follows a2kay's own rules exactly, as if made from scratch today: same ids, layout, kinds and conventions any user gets. Never a vault-only convention: where the vault and a rule disagree, fix the vault, or, if the rule is wrong, change a2kay. | A cleanup set every link label to the full title, a rule made up for one vault rather than the one a2kay enforces (2026-10) |
| 13 | **What a2kay enforces or ships agrees with the design, in writing.** A rule the code enforces is stated where agents read it (the engine constitution, `CONTEXT.md`); what `init` writes (kinds, seeds, jobs) matches today's ADRs. | Doctor's content rules lived only in code and the vault held 1,310 warnings; the seed constitution still taught the removed `statement` (2026-10) |

### working-with-agents.md

- No memory files for project facts: put them in ADRs, `CONTEXT.md` or a bead. Hidden memory forks the truth.

### gate.md

- prek owns the hooks, from `.config/pre-commit-config.yaml`. bd never installs its own (`bd init --skip-hooks`; `bd hooks install`
  is never run): bd's hooks beside another manager's silently stop blocking commits.
- Local gate only (ADR 0079): run the full `just check` before publishing and keep its commit and result in the bead. The pre-push
  hook runs the same gate; no hosted check is evidence of Done. The one workflow builds, publishes and deploys the image on every
  push to main (ADR 0094) and runs no check. `just eval` stays outside the gate.

### testing.md

- Real-browser lanes live in `frontend/tests/browser/` (Playwright, node; never picked up by vitest, whose glob is `*.test.*`). They run
  against the UI vault: `backend/tools/contract/ui_vault.py` seeds 150 fictional entities in-process into a throwaway folder, fake
  models, and `--serve --port 0` serves it with `frontend/dist` and prints `URL http://127.0.0.1:<port>`; `--out DIR` (empty) keeps it.
- `just a11y [route]`: axe-core over four routes in light and dark, on demand, in neither `check` nor `check-all`. Report in
  `frontend/test-results/a11y/` (gitignored): `report.md` (P1 critical, P2 serious, P3 the rest, `check` = axe cannot decide),
  `report.json`, a PNG per violating node; exit 1 on P1 or P2. `just install` fetches Chromium. Plan: `docs/design/web-ui/ui-testing-strategy-2026-12.md`.
- `just ui-browser [filter]`: the layout probes (`frontend/tests/browser/layout/*.spec.ts`, project `browser`): computed style and geometry, one test per
  browser-pass defect, the defect number in the title. Not in `check`: it is the extra step `ui-browser` (`[tool.blueprint.gate] steps`), whose input
  glob in `.config/gate-inputs.toml` matches no file, so `check` skips it and `check-all` (every step) runs it; T9 (a2kay-lsdg.36) widens the glob.
  A probe red for a known defect is marked `test.fail` until its fix ticket lands, then runs plain. The page head carries `theme-init.js` (`frontend/public/`, copied flat into `dist/`; the CSP forbids inline script); `frontend/tests/dist-head.test.ts` guards it.

### architecture.md

- Edit the map and its enforcer config together; plant a forbidden edge, see the gate fail, remove it; record an ADR.
- Frontend areas (ADR 0099): `frontend/src/areas/<area>/` imports `frontend/src/shared/` and itself, never another area or `app/`; `shared/` never imports an area or `app/`. Enforcer: `frontend/.dependency-cruiser.cjs` (`area-no-area`, `shared-no-areas`, `areas-no-app`), guarded by `frontend/tests/architecture.test.ts`. A thing two areas need moves to `shared/`. Styling (ADR 0099 item 6): utilities and the shadcn files in `shared/ui`, colours from theme tokens. Those files are Base UI underneath and keep shadcn's new-york classes, which the CLI writes only for Radix, so the parts swapped in by hand stay as they are (ADR 0099 history); `shadcn add` of a new part writes `base-vega` output, whose `data-horizontal:`-style variants need defining in `theme.css`; `frontend/tests/shared/styles/layer-guards.test.ts` fails on a stray `.css`, a selector in the three, a legacy class name, a raw colour or an old token name; raw Base UI imports only in `shared/ui` (`base-ui-only-in-shared-ui`).

### issue-tracker.md

- Issue ids are `a2kay-<n>`. `bd prime`: the full command reference and the session-close protocol.
- Specs live in beads: `grill-with-docs` → `to-spec` → `to-tickets` (ADR 0048). A spec goes into the epic bead's description,
  label `ready-for-agent`; tickets are child beads (`--parent=<epic>`). One ticket per commit.
- Wayfinding (`/wayfinder`): the map is one epic (`bd create --title "..." --type=epic --labels=wayfinder:map`, body Notes /
  Decisions-so-far / Fog); tickets are children (`bd create ... --parent=<map-id> --labels=wayfinder:<type>`, `<type>` one of
  `research`, `prototype`, `grilling`, `task`; pass `--no-inherit-labels` or the child inherits `wayfinder:map`; `bd children <map-id>`).
  Block with `bd dep add <blocked-id> <blocker-id>`; `bd blocked` and `bd dep cycles` check the graph. Frontier: `bd ready`, scoped
  by `--parent` or labels, first in map order wins. Claim: `bd update <id> --claim`, the session's first write. Resolve:
  `bd comment <id> "<answer>"` → `bd close <id>` (`--suggest-next` names what it unblocked) → a gist and link in the map's
  Decisions-so-far.

### domain.md

Single-context: one set of domain docs at the root, no per-package contexts.

| | | |
|---|---|---|
| Decisions | `docs/adr/NNNN-slug.md` | One file per decision topic, numbered, never renumbered (0001–0025 live in the owner's project vault, outside this repo). Living: rewritten when the decision changes |
| Behavior | `backend/tests/usecases/**/*.feature` and the unit tests | What the system does, as scenarios that run. A change's spec lives in its epic bead (ADR 0048) until the epic closes |
| Design docs | `docs/design/` | Longer-form design records (`docs/design/philosophy.md`, `docs/design/node-model-architecture.md`, `docs/design/primitive-shelf.md`, …) |

### python.md

| | |
|---|---|
| Suppress a lint rule per path in `backend/pyproject.toml` with a reason, not inline `# noqa` | Inline hides where the rule is weakened |
| A CLI rejects flags it does not know: `parse_args`, not `parse_known_args`, and keep `--help` (`add_help=True`) | A swallowed `--help` runs the command (a2kay-1k99) |
| Every command and subcommand describes itself and each option in `--help`; a verb's description is its whole docstring, the text its MCP tool carries. `backend/tests/cli/test_main_routing.py` walks the tree | `--help` is how an agent discovers the CLI (a2kay-f971) |

### compose.md

One compose file, `deploy/compose.yml`, a deploy input: every push to main builds, publishes and deploys the image (ADR 0094)
through `.github/workflows/image.yml`. Running the container: [docs/shared-server.md](docs/shared-server.md), "Run it in a
container"; build caching: "Build speed" there.

| | |
|---|---|
| a2kay's own image is `ghcr.io/yoselabs/a2kay:${IMAGE_TAG:?…}`, never a digest | The operator sets the tag built and tested, so the compose and the image come from one commit; the image is built after the commit, so no digest exists to write. `image-pin-exempt` exempts exactly this reference |
| The dependency layer reads only the `lock` stage's export, never `backend/pyproject.toml` or `backend/src/` | Anything else it reads rebuilds every dependency when that changes; read Docker's `CACHED` steps for the dependency layer |
| A build arg that changes per commit (`A2KAY_BUILD_*`) is declared after the last layer | An `ARG` invalidates every step after its first use, on every commit |
| Every deployment value is `${NAME:?<what breaks without it>}`; no value is written in the file | The file is published; `:?` fails the deploy when a value is missing |
| The deploy key is `${A2KAY_VAULT_SSH_KEY:-}` beside `${A2KAY_VAULT_SSH_KEY_FILE:-}`, the one `:-` among them | An ssh remote needs one of the two (an https remote needs none), which `:?` cannot say; the server refuses an ssh remote with neither, both set, and an unreadable or empty file, at start. The file form keeps the key out of `docker inspect` |
| The service has a `logging:` cap and `mem_limit` with `memswap_limit` | An unrotated stdout fills the disk; a server with no limit takes the host down with it. The numbers are measured in docs/shared-server.md, "Running on a VPS" |
| The image's `HEALTHCHECK` start period outlasts the slowest rebuild | A healer restarts an `unhealthy` container, and a restart during a rebuild begins it again; see the same section |
| No `build:`, no `ports:`, no bind mount | `compose publish` refuses `build:` and does not carry bind-mounted files; the homelab's overlay adds what names its fleet |
| A volume is a named key (`vault`, `config`, `models`); the homelab names it `a2kay_<key>` | Renaming a key orphans the data in the old volume |
| A new variable or volume is added to docs/shared-server.md's tables in the same change | That section is the contract the homelab placement is written against |

### mcp.md

- Pins: `fastmcp>=3.4,<4` and `mcp>=1.20,<2`, majors moved together. `mcp` is direct only for `mcp.types` content types. The
  shelf's `mcp-arg-errors`, `mcp-bridge`, `mcp-clients` and (tests) `mcp-steps` ride on them.
- Tools are declared, not hand-registered: each verb carries `verbs.read` / `verbs.write` on its router
  (`backend/src/a2kay/routers/_base.py`, `open_world=False`), and `backend/src/a2kay/mcp/server.py` builds one `verbs.App` over
  the routers. `verbs.lint` (`tests/mcp/test_mcp_surface_invariant.py`) fails a raw `.tool(`, `add_tool(` or `from_function(`.
  Change a tool by changing its verb, never the server module.
- No output schema, on purpose (`output_schema=None`, mcp-wire-v2 D18): the wire is lean text. This overrides mcp.md's "return a
  model" rule.
- Errors: `_WIRE.guard` and `ArgumentErrorMiddleware` (mcp-arg-errors) turn failures into `is_error` results with an actionable
  message.
- Two servers, one vault (owner decision 2026-10-29, confirmed 2026-11-11, a2kay-ba8o.39): the Mac is primary, Sol is for mobile;
  both write and sync by git (ADR 0040): one commit per write, a push ~30 s later, a fetch at start, every ~10 min and after a
  rejected push. A merge conflict locks the vault (every verb refuses except `admin.health`, `history_status`, `instance_info` and
  `sync`; `intro` shows the lock) until the owner resolves it and runs `a2kay sync`.
  - On the Mac, a Claude Code session uses the local a2kay (`mcp__a2kay__*`); disable the Sol connector there (Sol is the mobile
    and claude.ai path only).
  - Never write one entity through both before a sync has landed: the one case that locks the vault.

| | |
|---|---|
| Server object, tool registration, error mapping, annotations | `backend/src/a2kay/mcp/server.py` (+ `resources.py`): an adapter, no domain rules |
| Domain logic | `backend/src/a2kay/core`, `vaultfiles`, `routers`, `services`: importable and testable without `fastmcp` (import-linter, `just arch`) |
| Contract tests, snapshot | `backend/tests/contracts/` (`test_mcp_tool_list.py`, `mcp_tool_list.snapshot.json`, 13,978 B budget); in-memory `Client(fastmcp_server_from_components(...))` in `_surface.py` |
| Stdio smoke test | `backend/tests/runtime/test_serve_stdio_e2e.py` |

<!-- blueprint:begin -->
## Working agreement (managed by blueprint; do not edit between the markers)

Done = the bead's scenarios green and `just check` green. Never `--no-verify`. Code commit/push only on the owner's yes.
Task sync is always allowed, including under "don't push"; keep auto-push enabled.
Gate: `just check`, bare (no `|`, `>`). Run before `git push`; the hook then skips. One run per tree: never again on an unchanged tree. `just preflight` (about a minute) after writing the first implementation file and again before reporting: the quick steps and the whole-repo rules the gate shows last. Slow → background. Red → read its log, don't re-run. While fixing a red step, rerun only it with `just <step>`, then the whole preflight once at the end; otherwise never run parts alone. Verify with the repo's `just` recipes, never the tools raw (`uv run ruff`, `pyrefly`, `pytest`): a raw call skips the gate's receipts and its flags drift from the gate's.
Search with `rg`, never `grep` or `find`. No `head` or `tail` on gate or test output without need.
Run the app: `just dev up` (prints the urls; `just dev stop` when done). Never start a server another way, never pass a port.
Read a file below when its trigger applies, not before.

| file | read when |
|---|---|
| [docs/agents/constitution.md](docs/agents/constitution.md) | before changing anything: how work is done here |
| [docs/agents/working-with-agents.md](docs/agents/working-with-agents.md) | at session start and handoff: loop, rules, survey |
| [docs/agents/gate.md](docs/agents/gate.md) | when a check fails, or you add one or touch hooks |
| [docs/agents/testing.md](docs/agents/testing.md) | before writing or changing any test |
| [docs/agents/architecture.md](docs/agents/architecture.md) | before adding a module, dependency or layer |
| [docs/agents/issue-tracker.md](docs/agents/issue-tracker.md) | before creating, claiming or closing work (`bd`) |
| [docs/agents/editing.md](docs/agents/editing.md) | before changing more than three sites at once |
| [docs/agents/domain.md](docs/agents/domain.md) | before naming a concept or recording a decision; index: `docs/adr/INDEX.md` |
| [docs/agents/agent-briefs.md](docs/agents/agent-briefs.md) | before briefing an in-session coding agent, and before merging its branch |
| [docs/agents/writing-for-agents.md](docs/agents/writing-for-agents.md) | before writing text an agent reads: AGENTS.md, docs/agents, a skill, a prompt, a helper's brief |
| [docs/agents/python.md](docs/agents/python.md) | before writing or changing python code |
| [docs/agents/compose.md](docs/agents/compose.md) | before writing or changing compose code |
| [docs/agents/mcp.md](docs/agents/mcp.md) | before writing or changing mcp code |

Run `/blueprint` to audit this repo's setup; it changes nothing until the owner says yes.
<!-- blueprint:end -->
