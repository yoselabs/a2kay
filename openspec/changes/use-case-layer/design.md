# Design: use-case layer

## 1. Where a scenario goes

**Decision:** one goal is one `.feature` file. Its folder is the domain of the goal's first
`@spec:<capability>` tag. The map from domains to specs is in `tests/usecases/README.md`.

What the decision turns on: the next writer, usually an agent, must be able to work out where a
behaviour lives from the behaviour alone, without reading the suite. The research shows writers
who could not do that made a new file per change (24 files are named after a change).

| option | verdict | reason |
|---|---|---|
| mirror `src/` modules | ❌ | That is the unit layer. A use case crosses modules, so it has no single home. |
| actor folders (`agent/`, `owner/`) | ❌ as folders, ✅ as tags | Almost every goal is "agent over MCP", so one folder would hold most of the suite. |
| one folder per spec capability (59) | ❌ | Too many folders, and many hold one goal. |
| feature folders by product area (free naming) | ❌ | Two writers name the same area differently. |
| 7 domains keyed by the first `@spec` tag | ✅ | Every bead, change and error already names a capability. The key is derivable, and the tags make traceability a script. |

## 2. Steps

- One vocabulary (`STEPS.md`), one implementation (`conftest.py`). Phrases are used verbatim.
- Generic steps carry most of the weight:
  - a tool call with a JSON docstring;
  - a CLI run with output and exit-code checks;
  - a dotted-path assertion on the last result.
- Domain phrases stay only where they make the scenario read as a use case and are used at least
  twice.
- A step asserts only what the actor can see: results, refusals, files the actor reads. It never
  asserts on internal stores.
- `@pending` scenarios are collected and skipped. A missing step in an untagged scenario fails,
  so a typo cannot hide.

## 3. Isolation groundwork

Measured cost: about 0.3 s per agent scenario (vault build, server, client). A blank template
vault copies no faster than a fresh build, so there is no template. The populated `coldvault`
stays session-scoped.

In order, each with what breaks without it:

1. **An autouse hermetic env** sets `A2KAY_CONFIG_HOME`, `HOME`, `GIT_CONFIG_GLOBAL=/dev/null` and
   `GIT_CONFIG_NOSYSTEM=1` to tmp, and clears every other `A2KAY_*`. `HF_HOME` is pinned to the
   real cache.
   - Without it, the first CLI or owner scenario reads and writes the real
     `~/.config/a2kay/default`, can kickstart the real login item, and picks up the user's git
     hooks and gpgsign settings.
2. **Autouse stubs for `embed_documents`/`embed_query`** unless marked `model`, plus a fake LLM
   provider.
   - Without them, any server alive past search-warm's 30 s settle loads the real model
     (`a2kay-kg4o`), and `profile_regen` calls the real `claude` CLI.
3. **The source bugs fixed:** `RLIMIT_NPROC` (`a2kay-azii`), inherited stdin (`a2kay-eabf`) and
   `run_job` reopening the store under the CLI's lock (`a2kay-1tga`).
   - Without them, every job scenario that forks fails on macOS, and on-demand job runs cannot
     succeed at all.
4. **Actor fixtures:**
   - `agent` (exists) and a second session, `someone else`.
   - `owner`, a CLI runner with cwd, env and a unique instance name, in-process or as a
     subprocess.
   - `scheduler`, a spoke rig promoted from `tests/_spoke_rig.py`.
   - `git_vault`, a vault with a local bare remote.
5. **`wait_until(predicate, timeout)`**, plus settle, debounce and tick parameters passed into
   `build_serve_server`.
   - Without them, watcher, warm and scheduler scenarios sleep, and flake under load.
6. **A clock seam in `build_components`**, defaulting to wall time. The scheduler, daemon,
   history sync and feedback already accept one.
   - Without it, the created, updated and dedupe-window assertions cannot be exact.
7. **Ports:** always `port=0`. "No server" probes use a port known to be dead, never 8919.

Gate: scenarios run in `just check` like every test. Markers name slices; they never exclude.
- Spread across workers: MCP, CLI as a subprocess, git vaults, the spoke and HTTP on port 0.
- `xdist_group("serial")`: launchd, `Path.home()`, and in-process CLI that changes cwd.
- `xdist_group("coldvault")` plus `model`: scenarios that need the real embedder.

## 3a. Scenarios run on a git vault

Every use-case scenario's vault is a git repository with history on, as in production, where the
server owns the vault and git is its history (owner, 2026-10-09). Without git they would all pass
with history switched off, while the real vault always has it. That is the "two backends behind
one surface" drift AGENTS.md warns about, aimed at the whole layer.

| option | verdict | reason |
|---|---|---|
| plain vault by default, git only for `@git` scenarios | ❌ | Only the history scenarios would ever commit. A write that breaks only when a commit follows it would pass the whole layer. |
| run the layer twice, plain and git | ❌ | It doubles the time to cover a configuration production never uses. |
| **git vault by default** | ✅ | Every write commits as it would for real. With the git checks cached (`a2kay-ekuh`), a write costs 5 forks. |

- The filesystem probe with no history (no `.git` means 0 forks) serves unit tests and plain
  vaults. It is covered by its own unit tests, never by the layer.
- An agent's local loop may opt out of git to iterate. The gate never does.
- Other sync tools, such as iCloud, are not a history option and are not tested. The inbox
  scenarios about a sync tool's partial or conflict copies test a2kay's own drop-folder rules, not
  the tool.

## 3a-revised. The gate fakes only the commit (owner, 2026-10-09; supersedes 3a's gate rule)

Fable's review (`docs/research/usecase-test-prep.md` §13) showed that `a2kay-oub` lived in
`_screen`, the path rule that runs before git. A fake at the history port (`NullHistory`) skips
that rule, so it would have missed the bug. The fake therefore sits at the process seam:

1. **`RecordingHistory`**: `GitHistory` with only `_commit` replaced. It records the commit
   instead of running git. `_screen`, the LFS hold-back, the trailers and the lock all run in
   every scenario.
2. **An autouse invariant after every scenario:** nothing refused, nothing held back, not
   degraded, and every touched path in exactly one recorded commit. A scenario that means to
   write a refused path opts out with `@expects_refusal`.
3. **Path-shape tables in plain pytest** over every shape a verb emits, run through `refused()`,
   `_screen` and `record_dirty`: root note, a note inside `*.attachments/`, `token.png`, `.env`,
   move, a move of a refused path, delete, and the `orig_path` entries.
4. **An adapter contract suite on real git, about 15 tests:**
   - hooks skipped;
   - an LFS pointer, not the bytes;
   - trailers;
   - a rename detected from `moved`;
   - a locked index retried, then degraded;
   - a watcher commit beside a verb's commit;
   - a failing commit never fails the write.
5. **The `history` domain stays Gherkin on real git** for behaviour the owner would describe.
6. **Gate (owner, 2026-10-09):** `just check` runs every scenario on real git, with the
   adapter suite. Measured: 56 s against 39 s plain for 205 scenarios, after the fork trim.
   A nightly run was ❌: a break would surface a day after the commit that caused it.
   The recording history and its invariant served the inner loop (`just test-usecases`); both
   are retired (a2kay-myym, 2026-10-12): every scenario runs on real git.

No design fixes an absent example: the path-shape table (3) is where a new kind of name gets
its row.

## 3b. Speed and cost (measured 2026-10-09, under load 7–41)

| test | median per test |
|---|---|
| core unit | 0.6 ms |
| router unit (`test_entity_router`) | 243 ms |
| use-case scenario today | 724 ms |
| use-case scenario, fast profile | 250–300 ms (≈1.2× a router test) |
| CLI step as a subprocess / in-process | ~2,600 ms / 2–300 ms |

What a scenario spends:
- About 10 git forks: `build_identity` twice, `is_repo` on every write, the history-sync first tick.
- Ontology YAML parsing.
- Not the MCP layer: client enter and exit together cost under 100 ms.

Measured for scale:
- One shared server per worker, with no reset, is 25–30 ms per scenario. A test-only reset would
  cost an estimated 30–60 ms. It is not built; it is the next lever after the fast profile.
- The in-memory entity store is ❌: it builds no graph or search index, and every live scenario
  uses `find`.
- Copying a template vault is no faster than building one.

Inner loop:
- `pytest-xdist` doubles the wall time of small selections (worker start and import ~3.5 s each).
  Selections under ~25 scenarios run with `-n0`.
- The `spec(cap)` and `feature(name)` markers select in 0.1 s.
- `pytest-testmon` is ❌: it ignores `.feature` edits.

CPU, in a full `-n auto` run:
- The tests use about 1,280 cpu-s.
- Microsoft Defender adds about 815 cpu-s above idle by scanning the files the tests create, and
  Fortinet about 45. An exclusion is the owner's and IT's decision.
- Overlapping runs from parallel sessions multiply both; task 2.14 queues them.
- Model loads are ~100–150 cpu-s, from 20 loads across workers. LLM calls: none.
- An agent environment that sets `PYTHONDONTWRITEBYTECODE=1` recompiles ~4,000 modules per
  process. `import a2kay.serve` takes 4.5 s instead of 2.0 s.

## 4. Shelf

- ✅ **Gherkin inside shelf packages** (owner, 2026-10-10; was ❌) where the steps are shared ones.
  A package's own logic stays pytest: the mcp-bridge and git-porcelain trial grew 50–90% in lines.
  Each generic step or test double moves to its most related package, even as that package's
  only function; a new package only where none is related.
- ✅ **Shelf behaviours are tested in their package.** These are atomic-io, managed-region,
  yaml-merge, sidecars, any-markdown and mcp-arg-errors. An a2kay scenario checks only that a2kay
  wired them in: one scenario per package, through the real verb.
- **The error-envelope reader** (`envelope_of`, `assert_refused`) has 2 consumers, a2kay and
  a2web. It gets a ledger entry under `a2effect.testing`, not an extraction now.
- **`core.sections`** (heading split, slug ids, line parts) is a candidate to move into
  `any-markdown`, tracked separately.
  - After it moves, `find_then_read.feature` keeps only the find→read flow and the
    `unknown_section` refusal.

## 5. Not in this change

- Deleting or merging unit tests. The research found 8 clusters of the same behaviour asserted
  in several files; they will be pruned by diff-scoped mutation testing, not by count.
- Behaviour that is designed but not built: outbox, receipts, upload widget, and daemon
  stop/restart from the CLI.
