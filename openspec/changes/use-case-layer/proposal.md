## Why

Research `docs/research/testing-strategy.md` (bead `a2kay-x6i6`) measured the suite against the bugs
that escaped it:

- 39 of 71 closed bugs show up only across a sequence of verbs, across layers, or through the
  real client surface.
- A test found 1 of the 71. People found 17 in real use, cold agents found 21 and review found 30.
- 24 of 25 sampled spec scenarios have a test, but only 2 of those 24 run through MCP or the CLI.
- 2 of 13 user journeys have a test that drives them the way a client does.
- Fix tests pinned the one function that broke, so a sibling path broke later. This happened
  5 times: padded ids, then the graph verbs; reconcile, then boot; numeric ids, then slug ids.
- 67% of `feat` commits added a new test file instead of extending an existing one.

The `spike/pytest-bdd` spike ran 2 journeys as Gherkin through the FastMCP in-memory client. The 6
scenarios pass in ~3 s, the full suite stays green, and the shared step library gives every new
test an obvious place to go.

## What Changes

- A new test layer, `tests/usecases/`, of use cases written in Gherkin (pytest-bdd).
  - One goal is one `.feature` file.
  - Each file lives in one of 7 domain folders (entities, index, attachments, jobs, history,
    owner, surface; ADR 0045), chosen by its first `@spec:<capability>` tag.
  - Scenarios drive the surface the actor really uses: MCP for an agent; CLI, daemon or menubar
    state for the owner; the job runtime for the scheduler.
- One step vocabulary, `tests/usecases/STEPS.md`, implemented in `tests/usecases/conftest.py`.
  Scenarios use its phrases verbatim. A new phrase needs two uses.
- Tags:
  - `@spec:`/`@bug:` are traceability, read from the files.
  - `@agent`/`@owner`/`@scheduler` and the cost tags `@net @git @subprocess @slow @model @macos`
    are pytest markers.
  - `@pending` marks a scenario whose steps do not exist yet. It is skipped, not failed.
- Groundwork so every scenario runs isolated and in parallel. See design §3.
- The inventory: 39 goals and 212 scenarios, written from the journeys, the 71 closed bugs and the
  specs. Writing them surfaced 8 more bugs, filed as beads: `a2kay-azii`, `a2kay-eabf`,
  `a2kay-kg4o`, `a2kay-6vgd`, `a2kay-8kv6`, `a2kay-gv74`, `a2kay-1tga`, `a2kay-kcvj`.
- AGENTS.md "Tests-first" is reworded. A spec scenario maps to a test at the highest level that
  can observe it, and a workflow bug's regression test is a scenario in its goal's feature.
- New dev dependency: `pytest-bdd` 8.

## Impact

- Spec: new capability `use-case-tests`.
- Code: `tests/usecases/`, `tests/conftest.py` (hermetic env, embedder stubs), `pyproject.toml`
  (dev dependency, markers).
- Source fixes that the job and owner scenarios need first: `services/jobs/runner.py`
  (`a2kay-azii`, `a2kay-eabf`) and the `run_job` lock conflict (`a2kay-1tga`).
- Unit tests are not deleted or moved by this change. Pruning duplicates is a later change, judged
  by mutation testing.
