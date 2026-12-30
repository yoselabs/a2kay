# Testing strategy: use-case tests against unit tests, measured on a2kay

Status: research, 2026-10-08. Bead `a2kay-x6i6`. Nothing here is built or changed.

The owner made three claims:

1. The suite has too many unit tests.
2. Workflows break while the unit tests stay green, and that is the expensive failure.
3. Agents write new tests per change instead of finding, repurposing or enriching existing ones.

AGENTS.md §2 already states a strategy: "Tests-first (BDD/TDD): a spec scenario maps to a test."
So the question here is not "is there a strategy". It is "does practice match the stated
strategy, and where do bugs get through". Each claim is measured below and given a verdict.

How it was measured:

- Every closed bug bead (71) was classified by shape, by who found it, and by the level of the
  test its fix added.
- 25 spec scenarios were sampled (`random.seed(7)`) out of 1,210 and traced to tests.
- 272 test files (2,252 `def test_*`) were classified by how they enter the system.
- Fixture use, duplicate setup and overlapping assertions were counted, and test-file growth
  was taken from git history.
- External practice was gathered from primary sources (§6).

Each count comes from one agent pass, and none was cross-checked. The "would a use-case test
catch it" column is a judgment call, not a replay.

## 1. Verdicts

| claim | verdict | evidence |
|---|---|---|
| 1. Too many unit tests | **Refuted as stated.** The count is not the problem. The tests are at the wrong level and are duplicated. | 2,252 tests and 24/25 scenarios traced, so coverage of behaviour is high. Only 2 of those 24 run through MCP or the CLI. Overlap is real (§4), but it is duplication, not excess unit coverage. |
| 2. Workflows break while units are green | **Supported.** | 39 of 71 closed bugs are workflow-shaped. A test found 1 of 71 bugs, and that one was a flaky test. Real use found 38 and review found 30. Only 2 of 13 journeys have a client-level end-to-end test. |
| 3. Agents add instead of enrich | **Supported.** | 67% of `feat` commits created at least one new test file. 24 test files are named after an openspec change. Shared fixtures are almost unused (`vault`: 6 tests). `_setup` is redefined in 38 files and `_write` in 15. |

The core finding: the suite tests functions thoroughly and use cases almost not at all. The
bugs that reached the owner are mostly bugs in use cases.

## 2. Where bugs come from (71 closed bug beads)

| shape | count | what it means |
|---|---|---|
| Workflow (W) | 39 | shows only across a sequence of verbs, across layers, or through the real client surface |
| Unit (U) | 20 | reproducible by calling one function with bad input |
| Environment/data (E) | 12 | install, launchd, host tools, real-vault data |

| found by | count |
|---|---|
| review or audit | 30 |
| a cold agent driving MCP (the r3 contract runs, `p0h0.*`) | 21 |
| the owner, in real use | 17 |
| a test | 1 (the flaky `kjd`) |
| unknown | 2 |

What this table does not measure: beads record escapes only. A bug that a test caught during
development never became a bead, so "a test found 1" does not mean the tests catch nothing.
It means that the bugs which got past them were found by people and agents.

| level of the test the fix added | count |
|---|---|
| service | 22 |
| router (one call) | 16 |
| MCP/CLI surface, mostly single-call contract checks | 13 |
| core function | 10 |
| multi-step scenario | 4, all in `tests/entities/test_write_integrity_r3.py` |
| none | 5 |

Would a use-case test (an agent-shaped sequence of MCP verbs on a tmp vault) have caught it?

- Workflow bugs: 24 yes, 14 maybe, 1 no.
- Unit bugs: 1 yes, 9 maybe, 10 no.

So use-case tests are not a replacement for unit tests. They are the missing layer for the
bigger class of bugs.

### 2.1 Recurrence: a narrow fix test pinned one path, and its sibling broke later

This is the pattern behind "units green, workflow broken", and it repeats:

1. `3sa` → `wj2`. The fix test asserted on the graph store (`tests/routers/test_padded_id_identity.py:41`).
   Five days later the graph verbs returned nothing for padded ids.
2. `n9x` → `i777`. Reconcile refreshed search (`tests/services/graph/test_index_fan_out.py:54`). Boot
   bypassed the same fan-out, and this was found again 16 days later.
3. `21s` → `5zq`. Comment loss was fixed in the frontmatter parser. Five other write paths still
   dropped comments.
4. `p0h0.75` → `p0h0.86`. Numeric ids stopped being reused. Slug ids were reused the next day.
5. `d6n`. `ctx.list` was tested in-process only and broke over the spoke.

In each pair the second bug would have failed a test that runs the use case ("create with a
padded id, then use every graph verb on it"). A test of the one function that was fixed did
not catch it.

### 2.2 The AGENTS.md code rules address the minority class

The rules no linter enforces (one notion of absence, a returned handle is part of the contract,
two backends return the same types, a reader accepts every spelling) came from review-found
bugs, and three of the four are unit-shaped. None of them addresses workflow escapes, which are
the majority.

## 3. Where tests enter the system

| entry point | test files (overlapping) |
|---|---|
| core/service function only | ~125 |
| router | ~129 |
| real MCP server (FastMCP `Client`) | ~34 |
| CLI (subprocess or `cli.verbs.main`) | 11 |
| one test calling ≥3 distinct verbs at the MCP/CLI surface | ≤3, none shaped like a user task |

Spec traceability is good:

- 22 EXACT, 2 PARTIAL, 1 NONE out of 25.
- The NONE is a stale spec: `bootstrap-ontology` still describes the removed `stage` kind.
- The "a spec scenario maps to a test" half of AGENTS.md is followed. It is followed at the
  lowest convenient level: of 24 traced scenarios, 14 run at core/service/store, 8 at router,
  1 at MCP and 1 at CLI.

Journeys with one test that drives them the way a client does:

| journey | client-level end-to-end test |
|---|---|
| client connects via token or bridge | yes, `tests/mcp/test_client_bridge.py:55` |
| many sessions, one server | yes, `tests/owner/test_owner_bridge_e2e.py:50` |
| job runs, projection, serve boot | partial: real spoke or real boot, but checked through the router |
| capture a note, then find it | none |
| find, then read a section | none |
| link, see the backlink, read | none |
| attach a file | none. Nothing calls the `attachment` tool over MCP. |
| inbox sweep | none |
| owner daemon start | none (runs on fakes) |
| owner onboarding (intro → profile → intro) | none |
| feedback | none. Nothing calls `feedback` over MCP. |
| file a transcript or large file | none |

That is 2 of 13 covered. `src/evals/retrieval` (then `tests/retrieval_eval`) is the one use-case-shaped harness that exists.
It runs graded queries through `find` on a seeded fictional vault, scored by nDCG/Recall/MRR. It
covers one verb and enters one level below MCP.

## 4. Duplication and growth

### 4.1 Fixtures exist and are bypassed

- `tests/conftest.py` has `vault`, `git_vault`, `components` and `build_vault()`.
  - `vault` is used by 6 tests, `git_vault` by 1 and `components` by 2.
  - 1,294 tests take `tmp_path` and build their own vault: `build_vault(` 111 times, `init_and_build(` 111 times.
- Router and service built by hand:
  - `ValidationService(` is constructed 124 times in 81 files. `Vault.validation()` does the same and is used twice.
  - `EntityRouter(` is constructed 58 times in 54 files. No shared router fixture exists.
- Private helpers with the same job, redefined per file:
  - `_setup` in 38 files, `_write` in 15 (a copy of `Vault.write`), `_vault` in 13, `_layout` in 12, `_router` in 9.
- `tests/conftest.py`'s own docstring records that 48 modules hand-rolled the vault scaffold
  before 2026-09-13. The consolidation then did not stop it from happening again.

### 4.2 Same behaviour asserted in several files

| behaviour | files | near-duplicate tests |
|---|---|---|
| stale `if_version` refused with the current entity | 10 | 11 |
| MCP surface is exactly the eight tools | 6 | 10 |
| unknown type refused | 7 | 10 |
| ambiguous name refused with candidates | 6 | 9 |
| slug-named kind: id from title | 6 | 9 |
| value outside an enum refused | 5 | 6 |
| graph query by parent/backlinks/contains (router and store, same names) | 2 | 5 pairs |
| folder id wins over frontmatter id | 3 | 3 |

There are 20 test-name pairs with a 100% token match across files, and 66 at 60% or more. Most
pairs check one rule twice, once at the router and once at the store.

### 4.3 Growth pattern

| | commits | new test files | test-file edits |
|---|---|---|---|
| `feat` | 153 | 150 | 804 |
| `fix` | 92 | 31 | 135 |

- 102 of 153 `feat` commits (67%) created a test file.
- File names:
  - 24 are named after an openspec change.
  - 71 are named after a module, and 68 more start with a module name.
  - 109 are named after a behaviour or change phrase.
- 27 files were never edited after the commit that created them.
- 15 files created since September hold 1–2 tests each.
- A file named after a change has no natural home for the next change's test, so the next
  change makes its own file.

## 5. External practice

Sources are listed in §6. The verdicts are for an MCP server with one owner whose code is
written by agents.

| idea | verdict | why |
|---|---|---|
| Test pyramid (Cohn; Vocke 2018) as the main shape | ❌ | Its wide base is class-level tests, which is the current shape and the current failure. Its service layer is the right idea, but it is the thin middle. |
| Testing trophy (Dodds 2021): most effort in integration | ✅ principle | "The more a test resembles how the software is used, the more confidence it gives." |
| Honeycomb (Spotify 2018): mostly integration tests of one service through its own interfaces, few implementation-detail tests | ✅ best fit | One service, one interface (MCP/CLI), and a few pure parsers that deserve unit tests. |
| Sociable unit tests (Fowler) | ✅ | A real vault under `tmp_path` is cheap. No mocks are needed for the store. |
| Unit = unit of behaviour; test via public API; one test per behaviour, not per method (Beck's Test Desiderata; Google SWE book ch. 12; Ian Cooper) | ✅ | This is the rule that stops router+store duplicate pairs. |
| Cockburn use cases: actor, goal, main scenario, extensions | ✅ as the inventory format | One goal = one file. Its extensions are the cases inside that file. This gives every new test a place to go. |
| pytest-bdd / Gherkin, for the use-case layer only | ✅ untested here (revised 2026-10-08) | The first verdict (❌, "a second layer nobody reads") was wrong: the owner is the reader, and the shared library of step implementations is the test inventory that §4 shows is missing. A new use case is written from existing steps, which pushes agents to reuse code instead of adding new test files. Risk: step sprawl, where agents write near-duplicate steps and the duplication moves into the step library. Next: a spike on two uncovered journeys (attach a file; find, then read). Units stay plain pytest. |
| Example Mapping (Wynne 2015) | ✅ as a pre-change step | Map each rule to an existing scenario, or add an example to it. |
| ATDD outer loop (GOOS; Adzic) | ✅ outer loop only | A failing use-case test first, then units as needed. Cited from memory, not re-read. |
| Approval/snapshot tests for tool output and errors | ✅ with a gate | A risk with agents is that they re-approve a snapshot without reading the diff. The snapshot diff needs a human. |
| MCP tool-list contract snapshot | ✅ keep | It already exists (`tests/contracts/mcp_tool_list.snapshot.json`). |
| FastMCP in-memory `Client(server)` as the harness | ✅ | Official testing pattern. It is already used in `tests/mcp/test_mcp_resources.py:47`. It does not exercise stdio. For that, `test_serve_stdio_e2e.py` already exists. |
| LLM-in-the-loop evals (Anthropic, "Writing effective tools for agents", 2025) | ✅ for tool usability, ❌ as a regression gate | They are non-deterministic and slow, and a failure does not localise the cause. The cold-agent runs found 21 bugs, so keep them as discovery, then pin each find as a deterministic use-case test. |
| Tell the agent to write tests first | ❌ as stated | Böckeler (2026-08) found non-TDD agent runs wrote about 3× more tests with no mutation-score gain, and some TDD runs wrote self-confirming tests. It was a small sample. Her move was mutation testing plus approved scenarios. |
| Mutation testing, diff-scoped (mutmut; Google, Petrović & Ivanković 2018) | ✅ as the deletion and quality oracle | Delete or merge a test only if the set of surviving mutants does not grow. |
| Prune by coverage alone | ❌ | Coverage correlates weakly with fault detection once suite size is controlled (Inozemtseva & Holmes 2014). |
| Pseudo-tested methods (Vera-Pérez 2018) | ✅ cheap first pass | Finds tests that execute code but assert nothing that matters. |

No primary source measures test duplication by agents or prescribes a "where does this test
belong" rule. The inventory rule in §7 is inference from Cockburn, Beck's `plan.md` practice and
Böckeler. It is **untested**.

## 6. Sources

- Mike Cohn, "The Forgotten Layer of the Test Automation Pyramid", mountaingoatsoftware.com (2009, updated 2023)
- Ham Vocke, "The Practical Test Pyramid", martinfowler.com, 2018-02-26
- Kent C. Dodds, "The Testing Trophy and Testing Classifications", kentcdodds.com, 2021-06-03
- André Schaffer, Rickard Dybeck, "Testing of Microservices", engineering.atspotify.com, 2018-01-11
- Martin Fowler, "UnitTest", martinfowler.com/bliki, 2014 (rev. 2017)
- Kent Beck, Test Desiderata, testdesiderata.com
- Kuefler (ed. Manshreck), *Software Engineering at Google* ch. 12, abseil.io/resources/swe-book, 2020
- Ian Cooper, "TDD, Where Did It All Go Wrong" (talk; date unverified, 2013 or 2017)
- Alistair Cockburn, *Writing Effective Use Cases*, 2001
- Matt Wynne, "Introducing Example Mapping", cucumber.io, 2015-12-08
- pytest-bdd docs, pytest-bdd.readthedocs.io
- FastMCP testing patterns, gofastmcp.com/patterns/testing and /clients/transports
- MCP Inspector, modelcontextprotocol.io/docs/tools/inspector
- Ken Aizawa, "Writing effective tools for agents", anthropic.com, 2025-09-11
- Claude Code best practices, code.claude.com/docs/en/best-practices
- Kent Beck, "Augmented Coding: Beyond the Vibes", newsletter.kentbeck.com, 2025-06-25
- Birgitta Böckeler, "TDD inside the agent loop – theater or actual value?", martinfowler.com, 2026-08-10
- Hora & Robbes, MSR 2026, arxiv.org/abs/2602.00409 (agent commits touch tests 23% vs 13%, add mocks 36% vs 26%)
- "More Code, Less Reuse", arxiv.org/pdf/2601.21276, 2026 (agents produce more semantic clones; production code)
- Petrović & Ivanković, "State of Mutation Testing at Google", ICSE-SEIP 2018
- Inozemtseva & Holmes, "Coverage Is Not Strongly Correlated with Test Suite Effectiveness", ICSE 2014
- Vera-Pérez et al., "A comprehensive study of pseudo-tested methods", EMSE 2018, arxiv.org/abs/1807.05030

## 7. What this implies (draft, for decision)

Derived from §2–§4. None of it is decided.

1. **Add a use-case layer as the primary safety net.**
   - Create `tests/usecases/`, one file per user goal (Cockburn's "sea level": capture a note,
     find then read, link and follow backlinks, attach a file, sweep the inbox, onboard the
     owner, give feedback, move or delete with children, run a job).
   - Each test drives the FastMCP in-memory client on a tmp vault through a realistic sequence
     and asserts only on what the client sees.
   - Start with the 11 uncovered journeys in §3. By §2, this layer would have caught 24–38 of
     the 39 workflow bugs.
2. **A workflow bug's regression test goes into its use-case file.**
   - Add it as a new extension of that goal, plus the sibling paths. "Padded id" means every
     verb that takes an id, not only the one that broke.
   - This targets the §2.1 recurrence pairs directly.
3. **Give every test a place to go before it is written.**
   - A test belongs to a use-case file (behaviour seen by a client) or to a module file (pure
     logic: parsers, naming, ranking, validation rules).
   - Never create a file named after a change, bead or fix.
   - Before adding a test, search for the use case's file and extend it. A new file needs a new
     goal or a new module.
4. **One fixture layer.**
   - A single `kb` fixture gives a vault, a router and an MCP client.
   - Retire the 38 `_setup` copies and the 124 hand-built `ValidationService(` calls as files
     are touched, not in a big-bang rewrite.
5. **Unit tests stay, narrower.**
   - They stay for pure logic and for the unit-shaped bugs (20 of 71), where a use-case test
     would catch only 1.
   - A rule asserted at the router does not get a second copy at the store, and the reverse
     also holds (§4.2). Keep the higher copy unless the lower one is meaningfully faster or
     more precise.
6. **Prune by evidence, not by count.**
   - Run diff-scoped mutmut on the duplicate clusters in §4.2. Merge or delete a test only if
     the set of surviving mutants does not grow.
   - Do not prune on coverage.
7. **Reword AGENTS.md "Tests-first".**
   - Change it to: a spec scenario maps to a test **at the highest level that can observe it**.
     For behaviour an agent sees through MCP, that level is the use-case file.
   - Keep cold-agent contract runs as a discovery tool, and pin every find as a deterministic
     use-case test.

Defaults proposed for two more questions:

- **Gate the use-case layer in `just check`.** The FastMCP in-memory client is fast, and a
  separate target is how a layer ends up never run.
- **Tag each spec scenario with the use-case file that covers it.** That turns the §3
  traceability check into a script instead of a sampling pass.

## 8. Two follow-up hypotheses (2026-10-08)

Measured on 155 src modules, of which the 135 with ≥20 non-blank LOC were correlated. Tests
were attributed to a module in two ways: by the imports in each test file, and by
`pytest --cov-context=test` (how many distinct tests execute at least one line of the module).

**Hypothesis: the number of tests an agent wrote for a module estimates its complexity.**
Verdict: ❌ **refuted.**

| signal | Spearman vs LOC | vs radon cc (cyclomatic complexity) | vs fan-in |
|---|---|---|---|
| tests attributed by import | 0.55 | 0.41 | 0.32 |
| tests that execute the module (coverage) | 0.27 | 0.27 | 0.67 |
| LOC itself | — | 0.86 | — |

- LOC tracks complexity far better than any test count does.
- The most-tested modules are small `core/` leaves that are cheap to test:
  - `core.typed_errors` has cc 3 and 101 tests, because 94 test files import it to assert error codes.
- The most complex `services/` modules have few or no tests aimed at them directly. They are
  reached only through other modules:
  - `services.retrieval`: cc 325, 18 tests.
  - `services.link_resolution`: cc 129, 0 tests.
  - `services.query_filter`: cc 113, 0 tests.
- So a test count measures how easy a module is to test and where it sits in the layers, not
  how complex it is.

**Hypothesis: a large cluster of tests around a module marks a candidate for extraction to the shelf.**
Verdict: ❌ **refuted as stated.**
- What found the one real candidate was low fan-out (few imports of other a2kay modules), not
  the test count. Of the top-15 most-tested modules, one is a candidate:
  - `core.vault.sections`: 401 LOC, cc 145, no a2kay imports. It does markdown → heading sections,
    slugs and byte-budgeted views. It is not on the shelf.
  - The shelf's `any-markdown` has no sections, so evolving `any-markdown` is the natural home.
  - Blocker: the budget constants (`READ_BYTES`, the outline row frame) must become parameters.
- Other neutral candidates (`core.vault.attachments` path guard, `core.files.frontmatter_io`) all import
  `core.typed_errors`, so errors must be injected before any of them can move.
- `core.cursor` is already shelved as `keyset-cursor`.

**Hypothesis: tests mirror the application's layers.** Verdict: ❌ **refuted.**
- Six src layers have no tests directory: owner, transport, menubar, jobsdk, cli, wire.
- The 72 top-level `tests/*.py` files hold 407 tests that span every layer.
- Many tests in `tests/routers` test `core` code: 243 of them attribute to `core` and 202 to
  `routers`.
- Mirroring is worth having for the unit layer, with one rule: each layer tests only its own
  contract (§4.2).

Also found in passing:

- The stale `bootstrap-ontology` scenario that still names the `stage` kind.
- The traceability pass reported a real client name in a test fixture. This breaks the no-real-data
  rule and needs a scrub. The location was deliberately not recorded here.

## 9. pytest-bdd spike (2026-10-08)

Branch `spike/pytest-bdd` (worktree `.claude/worktrees/bdd-spike`). It is not committed.

What was built:
- `tests/usecases/features/find_then_read.feature` and `attach_a_file.feature`: 2 journeys,
  6 scenarios, plain English.
- `tests/usecases/conftest.py`: the step library, 22 steps in ~200 lines. Every step drives
  the real MCP server through the FastMCP in-memory client on a tmp vault, so it asserts on
  what an agent receives, including error envelopes.
- One `scenarios(...)` line per journey file.

Results:
- 6 scenarios pass in ~3 s.
- A deliberately broken expectation fails at the right step with a readable assert.
- ruff, ruff format, pyrefly and codespell are clean.
- The full suite stays green with the plugin installed: 3,391 passed.

What it showed:
- ✅ **Readability.** A journey reads as a use case. The step code is ordinary pytest.
- ✅ **Reuse starts immediately.** The second feature reused the "fresh vault", "a project
  with body" and "the call is refused with" steps from the first.
- untested: **step sprawl at scale.** Two features cannot show it. It needs about 10 journeys
  before near-duplicate steps would appear.
- Writing the scenarios surfaced two behaviours no existing test pins from the client side:
  1. `read` with a section given by its heading (`Risks`) is refused with `unknown_section`.
     Section ids are slugs (`risks`). The refusal lists the allowed ids, so an agent can
     correct itself. The behaviour is now pinned as a scenario.
  2. `find` does not search attachment text. After `minutes.txt` is attached, a find for a
     word in it returns nothing. It is not pinned. It may belong to the in-flight
     `attachment-text-reads` change.

Friction:
- Steps are sync while the MCP client is async. One `asyncio.Runner` per scenario holds the
  session across steps (the `agent` fixture).
- pyrefly skips paths under `.claude/`, so in a worktree it must be pointed at the files.
- The repo has no `.python-version`. A fresh worktree's `uv` picked Python 3.13 and failed to
  build `lxml` 4.9.4, and `UV_PYTHON=3.12` was needed.

## 10. From spike to change (2026-10-08)

The use-case layer is now the openspec change `use-case-layer`, on branch `spike/pytest-bdd`
(uncommitted). It validates under `--strict`.

- **Inventory.** 39 goals and 212 scenarios across 7 family folders. 7 scenarios run; 205 are
  `@pending`, which means the steps are written but not implemented, so pytest skips them.
- **Step sprawl, measured.** Four agents writing in parallel proposed 201 new step phrases for
  212 scenarios. That is the sprawl risk from §9, now observed. One merge pass brought the
  vocabulary to 68 phrases, and a checker confirms every step in every feature matches exactly
  one of them.
  - Conclusion: the step library does not prevent sprawl by itself. A fixed vocabulary file and a
    checker in `just check` do (change task 2.8).
- **Bugs.** Writing the scenarios against live behaviour surfaced 8 bugs, filed as `a2kay-azii`,
  `a2kay-eabf`, `a2kay-kg4o`, `a2kay-6vgd`, `a2kay-8kv6`, `a2kay-gv74`, `a2kay-1tga` and
  `a2kay-kcvj`.
- **Full suite** with the layer collected: 3,392 passed, 207 skipped.

## 11. Historical 3.5 s line and model layer (2026-10-11)

Superseded runtime policy (owner, 2026-12-30): one limit of 10 s CPU per test, including subprocess
CPU in the call phase; no duration tier or separate lane. The old timings and commands below
are historical evidence, not current instructions. Real models remain evals only (ADR 0067).

Owner decision: a test over 3.5 s is a defect, and real models run only in one layer
(`a2kay-ih1o`, `a2kay-dvce`). Measured in the test container (`--durations`, `-n auto`).

| | before | after |
|---|---|---|
| `just test` (suite + coverage) | 87 s, 2,527 tests | 56-60 s, 2,475 tests |
| suite alone | 83 s | 48-56 s |
| tests over 3.5 s in the gate | 33 | 6-15, all from CPU contention: each is under 3.5 s alone (1.5-3.2 s); the spread is machine load, another container slot was busy |
| `just check-host` without a model cache | not possible: the gate loaded the model | 60 s for `test` + `test-model`, which prints SKIPPED |
| `just test-model` with the cache | in the gate | 106-112 s |

How the 33 were handled:

- **Moved to the model layer (17).** The 16 `model` tests (search matches, index, embed model)
  and the cold-vault setup. `test_search_matches.py` now runs on one worker
  (`xdist_group`), because each worker had built its own warm store.
- **Fixed (5).** Two watcher tests waited out a 10 s poll when they expected nothing; they now
  wait 5 debounce windows. The bridge-restart test held the server up for a fixed 5 s; it now
  holds it until the waiting call is answered. The many-due-jobs scenario ran 2 s jobs; they now
  run 0.75 s. The verify-attachments CLI test ran `python -m a2kay` as a child; it now runs in
  process (`tests/_cli.py`), as do the doctor, admin-sync and init-only CLI tests.
- **Contention only (11).** The history scenarios (`tests/usecases/test_history.py`) take
  1.5-2.7 s alone. They cross 3.5 s only when every core is busy.
- **Marked `slow`: none.** The two old `@slow` scenarios take about 1.5 s and lost the tag.
  `just test-slow` says so instead of failing on an empty selection.
- **Closest to the line:** the profile-regeneration job test, 3.2 s alone (two job children).

Found on the way: before this change, the cold-vault text questions marked `model` ran on hash
vectors whenever a test without the mark warmed the session vault first. They now always embed
for real. This costs about 100 s, once, inside `just test-model`.
