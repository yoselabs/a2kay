# ADR 0044 — Use cases are tested as Gherkin goals through the real surface

**Date:** 2026-10-09
**Status:** Accepted (owner, 2026-10-08/09, after the research in `docs/research/testing-strategy.md`,
a two-journey spike, a 39-goal inventory and a vocabulary merge; OpenSpec change `use-case-layer`).
Amends AGENTS.md §2 "Tests-first".
Amended 2026-10-10 (owner): Gherkin is allowed inside shelf packages where steps are shared; each
generic step or test double moves to the package most related to it.

**Y-statement:** In the context of a suite of ~2,250 tests that traces 24 of 25 sampled spec
scenarios but drives only 2 of 13 user journeys the way a client does, while 39 of 71 closed bugs
were workflow-shaped and a test found only 1 of the 71, facing an agent-written codebase where 67%
of feature commits added a new test file instead of extending one, we decided:

- on **a use-case layer in `tests/usecases/`**: one Gherkin `.feature` file per actor goal, driven
  through the surface the actor uses;
- that each file sits **in one of seven domain folders, chosen by its first `@spec:` tag**;
- that every scenario is written **from one fixed step vocabulary, checked by script**;
- that **unit tests stay** for pure logic and single-call rules.

We accept a second text layer (feature files plus step code), a new dev dependency (`pytest-bdd`),
and groundwork before most scenarios can run.

## Context

- **Research:** `docs/research/testing-strategy.md` §1–§8 holds the escape analysis, the
  traceability sample, the duplication clusters and the external practice.
- **Spike:** §9. Six scenarios ran through the FastMCP in-memory client in ~3 s.
- **Inventory:** §10. 39 goals and 212 scenarios. Four parallel writers proposed 201 step phrases;
  one merge pass brought the vocabulary to 68.
- **Isolation audit:** `openspec/changes/use-case-layer/design.md` §3.

## Decision

1. **A use case is a goal an actor would state as a task.** One goal is one `.feature` file: the
   main success scenario first, its extensions after it. A single-call rule is a unit test.
2. **Folder = domain of the first `@spec:<capability>` tag.** There are seven domains: entities,
   index, attachments, jobs, history, owner, surface. They are named after what the code is about
   and shared with the application code (ADR 0045). `tests/usecases/README.md` maps the 56
   product capabilities to them.
3. **Scenarios drive the actor's real surface:**
   - an agent through the MCP tools via a client;
   - the owner through the `a2kay` CLI or the daemon;
   - the scheduler through the job runtime.
   `Then` steps assert only what that actor sees.
4. **One step vocabulary.** `tests/usecases/STEPS.md` holds the phrases, used verbatim. A check
   fails on any step that matches no phrase. A new phrase needs two uses and a failed attempt to
   parameterize an existing one.
5. **`@pending` scenarios are collected and skipped.** A missing step without the tag fails.
6. **Tags:**
   - `@spec:` and `@bug:` are traceability.
   - Actor tags (`@agent @owner @scheduler`) and cost tags (`@net @git @subprocess @slow @model
     @macos`) are pytest markers.
   - Markers name slices of `make check`; they never exclude from it.
7. **A workflow bug's regression test is a scenario in its goal's feature**, tagged `@bug:`, and
   it covers the sibling paths too, for example every verb that takes the id, not only the one
   that broke.
8. **Unit tests stay** for pure logic and single-call rules. Duplicates are pruned later, judged by
   mutation testing, never by count or coverage.

## Alternatives

### How a use case is written

| option | verdict | reason |
|---|---|---|
| Plain pytest functions named after the behaviour | ❌ | Gives nothing that tells a writer a test already exists or which helper to reuse. The 38 `_setup` copies are what plain helpers produced. |
| **Gherkin via pytest-bdd** | ✅ | The owner reads a goal as text. The step vocabulary works as the test inventory that was missing. |
| Execute openspec scenarios directly | ❌ | The specs hold 1,210 scenarios at capability level, with free-form GIVEN/WHEN/THEN. Running them would rebuild the unit layer in a new syntax, and it would bind the specs' prose to test code. |
| LLM-in-the-loop agent evals as the gate | ❌ as the gate, ✅ for discovery | They are non-deterministic and slow, and a failure does not locate the cause. Cold-agent runs found 21 bugs; each find is then pinned as a scenario. |
| Approval snapshots of whole tool transcripts | ❌ | An agent re-approves a diff it has not read. Snapshots stay for the tool-list contract only. |

### Where a scenario lives

| option | verdict | reason |
|---|---|---|
| Mirror `src/` modules | ❌ | That is the unit layer, and a use case crosses modules. §8 found the tests do not mirror the source layout today either. |
| Actor folders | ❌ as folders, ✅ as tags | Nearly every goal is "agent over MCP", so one folder would hold most of the suite. |
| One folder per spec capability (59) | ❌ | Too many folders, many holding one goal, and a goal crossing three capabilities has three equal homes. |
| Free product-area folders | ❌ | Two writers name the same area differently, which is the drift the research measured. |
| By journey document (J1–J5) | ❌ | The journeys are sessions, not goals, and several describe behaviour that is not built yet. |
| Flat folder | ❌ | 39 files today and growing; with no grouping, a writer cannot see a neighbour to extend. |
| **Domain of the first `@spec` tag** | ✅ | Derivable from the capability name, which every bead, change and error already carries. The tag also makes traceability a script. |

### What the grouping is called

| name | verdict | reason |
|---|---|---|
| family | ❌ | Invented for this change. No one reads it and knows what it means. |
| module | ❌ | Already means a Python file in `src/`, and the grouping does not follow modules. |
| package | ❌ | Already means a Python package, and a shelf package. |
| feature | ❌ | Gherkin's `Feature:` is one file, one goal. Two meanings in one folder. |
| capability | ❌ | Already the openspec unit, one of 59. A group holds several. |
| area | ❌ | The glossary bans "area" (a project's `horizon` replaced it). |
| bounded context | ❌ | a2kay is single-context (`docs/agents/domain.md`). Seven contexts would claim a split the code does not have. |
| **domain** | ✅ | The usual word for a part of the product grouped by what users do in it. Free in this repo's glossary. |

### Which surface scenarios drive

| option | verdict | reason |
|---|---|---|
| Router functions | ❌ | That is where most tests run today, and where the 5 recurrence pairs slipped through. |
| **FastMCP in-memory client** | ✅ default for agents | The real tool schemas and the real error envelope, at ~0.3 s per scenario. |
| stdio or HTTP subprocess for every scenario | ❌ as default | It costs seconds per scenario. It is kept for the few transport goals (bridge, two sessions), tagged `@subprocess`/`@net`. |

### How the step vocabulary is governed

| option | verdict | reason |
|---|---|---|
| A shared step library only | ❌ | Measured: four parallel writers proposed 201 phrases for 212 scenarios. |
| **A fixed vocabulary file plus a checker in `make check`** | ✅ | The merge brought it to 68 phrases, and the checker keeps it there. |

### What happens to scenarios that are written but not implemented

| option | verdict | reason |
|---|---|---|
| Unwired feature files | ❌ | Invisible to pytest. Nothing shows how much is left, and nothing parses them. |
| `xfail` | ❌ | It reads as "known broken behaviour", and it passes silently when the step later exists. |
| Auto-skip on any missing step | ❌ | A typo in a step becomes a permanent skip. |
| **`@pending` tag, skipped; a missing step otherwise fails** | ✅ | The backlog is visible in every run, and typos still fail. |

### Where the layer runs

| option | verdict | reason |
|---|---|---|
| A separate make target | ❌ | A layer outside the gate stops being run. |
| **In `make check`, sliced by markers** | ✅ | Cost is controlled by `xdist_group`, not by exclusion. |

### What goes to the shelf

| option | verdict | reason |
|---|---|---|
| Gherkin inside shelf packages | ✅ amended (owner, 2026-10-10) | Where the steps are shared ones (`mcp-steps`, `json-match`, a2effect's refusal step). A package's own logic stays pytest: a trial rewrote mcp-bridge and git-porcelain as features and both grew 50–90% in lines, because their steps were theirs alone (reverted, 2026-10-10). Was ❌: "readers are developers, a surface is 1–5 functions". |
| Shelf steps and test doubles | ✅ amended (owner, 2026-10-10) | Each generic piece goes to the package most related to it, even when that leaves a package with one function; a new package only where none is related. Product phrases stay in a2kay. Was ❌: "step phrases are product vocabulary". |
| **The envelope reader (`envelope_of`, `assert_refused`), SHELVED at count 2** | ✅ | It lives in a2kay and a2web. Its home when promoted is `a2effect.testing`. |
| Shelf behaviours re-proved in a2kay scenarios | ❌ | They are tested in their packages. a2kay checks the wiring only: one scenario per package. |

## Consequences

- AGENTS.md §2 "Tests-first" is amended. A spec scenario maps to a test at the highest level that
  can observe it, and a workflow bug's regression test is a scenario in its goal's feature.
- The isolation groundwork comes before any domain is un-pended: hermetic env, model and LLM
  stubs, and the job-runner bugs `a2kay-azii`, `a2kay-eabf`, `a2kay-1tga`.
- Writing the inventory against live behaviour found 8 bugs, labelled `found-by-usecase`.
- The unit suite does not shrink yet. Its 8 duplicate clusters wait for mutation testing.
