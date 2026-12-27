# Test merges, test lineage, and function complexity

Research for openspec `use-case-layer` §3b, after the mutation prune (`unit-prune-ledger.md`). Branch
`spike/pytest-bdd`, nothing committed, no file under `src/` or `tests/` changed. Three hypotheses from the
owner, each measured: (1) the suite shrinks a lot through `parametrize` and fixtures, (2) mapping each test
to the code it targets shows what is redundant, (3) functions that mix concerns multiply tests and
surviving mutants.

**Verdicts in one table**

| hypothesis | verdict | the number that decides it |
|---|---|---|
| 1. Large merge opportunity via `parametrize` | ❌ **refuted** for test bodies, ✅ for helpers | 4 AST-identical test pairs in 1,765 functions. The B pass already took 125. What is left: ~42–58 functions, and ~320 lines of copy-pasted helpers |
| 2. Lineage shows redundancy | ✅ | 81% of unit tests have a mechanically derivable *act target*. 32 functions are the act target of 711 tests (54%). Only 46 of 181 files under `tests/{core,services,routers,bootstrap}` follow the AGENTS §2 mirror rule |
| 3. Mixed-concern functions multiply tests and survivors | ⚠️ **weak, mostly size** | ρ(cc, tests reaching) = +0.10, ρ(cc, survival *rate*) = +0.11. The concentrated signal is fan-out: the 14 functions with ≥15 collaborators (1% of functions) are the act target of 216 tests (16%) |

The biggest lever this research found is none of the three. It is **running the domain-wide prune on
`entities` and `index`**, which never got the `scripts/prune/run.py` pass. Its own `select()`, replayed on
this run's contexts, makes 828 + 413 test functions candidates (ranked list, item 1).

## 0. Inputs and method

- **Census** (AST, `tests/` without `tests/usecases/`): 293 `.py` files, of which 261 are `test_*.py`.
  1,765 test functions (143 already parametrized), 36,926 lines.
- **Coverage contexts**: a fresh whole-suite run in the container (`a2kay-test` image rebuilt from this
  worktree, `--cov-context=test`, the prune's `scripts/prune/coverage.toml` and marks
  `not model and not macos and not slow`). Result: 2,401 passed in 127 s. The image holds the worktree as it
  is, including another session's uncommitted edits to 7 files (`owner/daemon.py`, `services/jobs/runner.py`,
  `jobsdk/main.py`, `mcp/server.py`, `services/jobs/protocol.py` and two test files). Lineage on those modules
  reflects that uncommitted code. Tests marked `model`, `macos` or `slow` have no lineage data. 1,640 unit test functions and 199
  scenarios have contexts. The cached `a2kay-prune-ctx` volume was stale (key `ca1185b9…` against tree
  `cc7d3e33…`, with 7 files changed since) and was not used.
- **Function spans**: 1,464 functions and methods in `src/a2kay`. A covered body line (not the `def` line)
  means the function ran.
- **Mutants**: `.prune/{attachments,history,jobs,owner,surface}/mutants.json`, 5,126 mutants mapped onto
  284 functions. `entities` and `index` have no `.prune/` report.
- Scripts are throwaway, in the session scratchpad: AST clustering, the side-effect checker, lineage and the
  delta prototype. Nothing was added to the repo.

### Where the 36,926 unit-test lines are

| kind | lines | share |
|---|---|---|
| test bodies | 14,361 | 38.9% |
| blank | 8,442 | 22.9% |
| module-level helpers (non-fixture) | 4,643 | 12.6% |
| docstrings | 2,749 | 7.4% |
| imports | 2,299 | 6.2% |
| module constants / tables | 1,680 | 4.5% |
| `parametrize` tables | 1,323 | 3.6% |
| comments | 1,000 | 2.7% |
| `@pytest.fixture` functions | 327 | 0.9% |

Fixtures hold 0.9% of the lines and private helpers hold 12.6%. The suite does setup through file-local
`_setup()` functions, not fixtures. That is the real merge surface (§1.3).

## 1. Merge opportunities (hypothesis 1)

### 1.1 Test bodies: the clusters are gone

The normalisation replaces literals with type placeholders and locals and arguments with positional names.
It drops docstrings and keeps attribute and call names, because those names are the shape.

| pass | clusters | functions in them | functions saved by merging |
|---|---|---|---|
| exact skeleton | 4 | 8 | 4 |
| skeleton without fixture args | 4 | 8 | 4 |
| same file, statement-sequence similarity ≥ 0.8 | 15 | 31 | 16 |
| same **act target** (§2) and similarity ≥ 0.7, any file | 31 | 73 | 42 (956 lines in members) |
| …of which cross-file | 6 | 18 | 12 (314 lines in members) |

**Why so few:** the third prune pass ("B: merged into tables") already turned 125 functions in 55 files into
`parametrize` tables. What was mechanical is done. The same ledger measured the cost: tables *add* lines
(8,312 → 8,449 in the merge-only files). Parametrizing cuts functions. It does not cut items, and it cuts
lines only when the rows replace setup.

Top remaining clusters (act target · members · merged form):

| # | act target | members | merged form | saves |
|---|---|---|---|---|
| 1 | `services/addressing.py:34 resolve` (jobs firing through the spoke) | `test_profile_regen_e2e.py:54` (58L), `test_scheduler_e2e.py:53` (43L), `test_reactive_reconcile_e2e.py:48` (56L), `test_change_events_e2e.py:46` (40L) | one e2e parametrized over (trigger, expected overlay), or 3 of the 4 deleted as twins of `tests/usecases/jobs/` scenarios. jscpd also flags `change_events_e2e:17 ↔ scheduler_e2e:20` (20 lines) | −3 fn, ~−120 L |
| 2 | `services/jobs/runner.py:141 run_job` | `test_runner.py:70,82`, `test_runner_args.py:72,85` | one table `(job_src, args, expect_status)`; the two files share a 3-statement setup prefix | −3 fn, ~−25 L |
| 3 | `routers/entity.py:200 EntityRouter.create` (composition refusal) | `routers/test_composition_validation.py:217,231,253` | `parametrize(child_kind, expected_message)` | −2 fn |
| 4 | `services/reconciler.py:142 reconcile` | `services/files/test_reconciler.py:79,157,171` | `parametrize(edit, expected_event)` | −2 fn |
| 5 | `routers/admin.py:411 resync_link_names` | `routers/writes/test_resync_link_names.py:30,54,64` | `parametrize(body_before, body_after)` | −2 fn |
| 6 | `services/validation.py:901 validate_entity` | `services/entity/test_field_type_validation.py:38,45,98`, `services/ontology/test_strength_enum.py:33` | one table `(field_spec, value, code)` across both files | −3 fn |
| 7 | `routers/entity.py:482 attachment` | `routers/entity/test_entity_raw_attachments.py:211,229,241,266`, `routers/entity/test_entity_retrieval.py:127,136` | two tables: found-by-name, refused-reference | −4 fn |
| 8 | `routers/graph.py:290 validate_vault` | `routers/entity/test_type_mismatch.py:77,87,95,111`, `routers/test_composition_validation.py:173,186` | `parametrize(vault_shape, expected_finding)` | −3 fn |

Smaller pairs: `routers/admin/test_admin_router.py:91/115` and `100/124` (AST-identical), `routers/entity/test_entity_router.py:53/68`,
`services/search/test_embed_order_and_cache.py:149/164`, `routers/entity/test_entity_attachments.py:154/173`,
`services/graph/test_mention_clusters.py:108/124`, `core/schema/test_schema_shape.py:21/28/39`. The full list is 31 groups.

### 1.2 Setup that should be fixtures

| finding | count | where | fix |
|---|---|---|---|
| private `run()` = `asyncio.run` copies | **21** two-line copies of `tests/_helpers.py:27 run` (~42 lines plus 21 `import asyncio`) | `routers/admin/test_admin_history.py:53`, `routers/admin/test_admin_verify_attachments.py:26`, `routers/discovery/test_ui_needs.py:26`, `routers/test_wire_v2_scenarios.py:35`, `services/files/test_id_not_reused.py:24`, … | import the helper. Its docstring says "28 byte-identical private copies before it existed once", and 21 came back |
| `def _setup(tmp_path)` | **36** files, 289 lines, 5 byte-identical | `routers/writes/test_double_escaped_body.py:28`, `routers/entity/test_entity_attachments.py:33`, `routers/entity/test_entity_raw_attachments.py:38`, `routers/entity/test_entity_retrieval.py:32`, `routers/entity/test_type_persistence.py:29` | conftest fixture `entity_router` returning `(router, layout)`. `EntityRouter(` is built by hand **56** times, `build_vault(tmp_path)` is called **88** times |
| `_drop(tmp_path, name, data)` | 5 identical | `routers/entity/test_entity_attachments.py:41`, `test_entity_raw_attachments.py:46`, `test_entity_retrieval.py:40`, `test_projection_e2e.py:40`, `test_self_correcting_errors.py:39` | `tests/_helpers.py` |
| one-line fixtures `c`, `_git`, `components`, `_layout`, `_version`, `_trust`, `_refs` | 11 + 9 + 7 + 5 + 5 + 4 + 3 identical | `services/search/test_find_*.py`, `services/test_history*.py`, `services/jobs/test_runner*.py`/`test_spawner*.py` | `conftest.py` per folder |
| same-named helpers in ≥ 3 files | 37 names | `_schemas` (12 files, 107 L), `_vault` (13, 106 L), `_components` (10, 62 L), `_router` (9, 68 L) | one fixture per name, where the bodies agree |
| cross-file, identical helper bodies | 38 clusters, 96 copies, **~320 lines** (530 if each `run` copy is sized as the 12-line original with its docstring; the copies are 2 lines) | — | the lines that can go for sure |
| 3+ shared leading statements in one file | 13 groups, ~125 statement lines | `routers/entity/test_entity_raw_attachments.py` (6 tests × 3 statements), `services/search/test_search_index.py` (5 × 4) | file fixture |

`pytest_generate_tests` and indirect parametrization: no case found. Nothing in the suite generates
parameters from data the test does not already hold. ❌, no use.

### 1.3 Clone detectors

| tool | run | result | verdict |
|---|---|---|---|
| pylint `duplicate-code` (min 6 lines, ignore imports, signatures, docstrings) | 8.8 s | 17 `R0801` hits, almost all import headers and `_setup` bodies (`routers/test_entity_raw_attachments:31 ↔ test_entity_retrieval:25`) | ❌ for merges: finds setup text, not test shapes. Its one output for the whole run lands on an unrelated file (`test_match_evidence.py:1`) |
| jscpd 4.0.5 (`--min-lines 6 --min-tokens 50`) | 22 s | 92 clones, 1,011 duplicated lines = **2.76%**, 21 same-file | ❌ as a gate: 2.76% is not a problem worth a gate. ✅ once, as a setup-duplication report: its top hits are the same `_setup`/`_drop` and e2e pairs as §1.2 |
| PMD CPD (Python) | not run: not installed, it needs a separate PMD distribution | token-based like jscpd, so it would find the same text | ❌ by equivalence, untested |
| the AST skeleton script (§1.1) | < 2 s | the only one that finds *shape* clones; act-target grouping removes coincidental matches | ✅, but its yield is now small |

## 2. Test lineage (hypothesis 2)

### 2.1 What a test targets

Coverage line sets do not record order, so "reached first" cannot be recovered. Three proxies were tried:

| proxy | how | result | verdict |
|---|---|---|---|
| mirror module (AGENTS §2) | `tests/<p>/test_<m>.py` ↔ `src/a2kay/<p>/<m>.py` | only **46 of 181** files under `tests/{core,services,routers,bootstrap}` mirror an existing module (49 of all 261, which also counts `contracts/`, `sensitivity/` and other folders the rule does not address). 66 sit at `tests/` root, 12 of them `_e2e` | ❌ as a source: the rule is 75% unfollowed where it applies |
| most specific function | the reached function fewest other tests reach | picks helpers: `graph_indexer._prune_unwalked` (47), `GraphStore.__enter__` (44) | ❌ noise |
| **act target** | the last call in the test body whose name is a src function the test dynamically reached (Arrange-Act-Assert), outside the 100 baseline functions that > 50% of unit tests reach (`field_types.parse`, `GraphStore.open`, `OntologyStore.__init__` …) | **1,323 of 1,640** tests resolved (81%), to 280 distinct functions | ✅ |

Act-target layer: services 587, routers 453, core 136, entrypoints 108, app 14, transport 12,
`verb_derivation` 12. One in three unit tests targets a verb, which is the scenario layer's job.

Act-target domain (`scripts/prune/domains.toml`), and how many of those tests are fully covered by
scenarios (every non-baseline function they reach is also reached by a scenario):

| domain | unit tests | covered by scenarios |
|---|---|---|
| entities | 604 | 364 |
| index | 295 | 86 |
| surface | 152 | 100 |
| history | 93 | 48 |
| jobs | 86 | 48 |
| owner | 54 | 31 |
| kernel | 23 | 17 |
| attachments | 16 | 7 |

### 2.2 Hotspots: functions with the most tests aimed at them

| tests | act target | radon cc | statements | fan-out | scenarios reaching |
|---|---|---|---|---|---|
| 105 | `routers/entity.py:200 EntityRouter.create` | 14 | 34 | 24 | 162 |
| 60 | `routers/entity.py:177 EntityRouter.read` | 6 | 9 | 6 | 103 |
| 51 | `routers/graph.py:220 GraphRouter.query` | 11 | 15 | 12 | 151 |
| 35 | `services/validation.py:901 ValidationService.validate_entity` | 8 | 22 | 15 | 161 |
| 32 | `routers/entity.py:301 EntityRouter.update` | 17 | 50 | 24 | 69 |
| 31 | `services/ontology_store.py:153 OntologyStore.get` | 1 | 1 | 1 | **0** |
| 28 | `routers/meta.py:70 MetaRouter.intro` | 6 | 8 | 6 | 22 |
| 24 | `routers/entity.py:482 EntityRouter.attachment` | 8 | 20 | 10 | 29 |
| 23 | `core/meta_schema.py:145 validate_type_definition` | 3 | 15 | 13 | 15 |
| 20 | `services/audit_store.py:105 AuditStore.query` | 16 | 9 | 3 | 18 |
| 13 | `routers/graph.py:290 GraphRouter.validate_vault` | 22 | 30 | 19 | 5 |
| 13 | `routers/entity.py:426 EntityRouter.delete` | 15 | 29 | 15 | 10 |
| 12 | `routers/search.py:61 SearchRouter.search` | 2 | 6 | 9 | **0** |

32 functions are the act target of ≥ 10 tests each, 711 tests in all (54% of the resolved tests). 110
functions have exactly one test.

- **Redundancy candidates:** 593 unit tests call a router, app or entrypoint function that a scenario
  also reaches. Top files: `routers/writes/test_links_as_values.py` (29), `routers/discovery/test_meta_router.py` (20),
  `routers/entity/test_entity_raw_attachments.py` (18), `routers/test_wire_v2_scenarios.py` (17),
  `routers/entity/test_entity_router.py` (17). Coverage only nominates them. Mutation decides (§5, item 1).
- **Gaps, the opposite finding:** no scenario in the context run reaches `OntologyStore.get` (31 tests),
  `SearchRouter.search` (12) or `OntologyRouter.register`/`describe`. Those unit tests are not redundant.
  The ontology verbs may have no use case. That is an inference from a run without `model`/`macos`/`slow`,
  so check it against the feature files before acting on it.

### 2.2a Addendum: the act-target rule, corrected

`test-shape-and-ownership.md` §3 read the top 11 by hand and found the "last call by bare name" rule
wrong for 176 of their 464 tests (38%): name clashes with test-local helpers (`_version`, 32) and
read-backs after the real act (`read`, `OntologyStore.get`, `GraphStore.outgoing`, `AuditStore.query`).
`scripts/lineage/build.py` uses a corrected rule: calls resolved through the test file's imports (a
test-local or `tests/` name is never the act, `x.m()` matches only src methods), the last call before
the first assert in evaluation order, and a read-back followed back to the earlier state-changing call
(a store's `query` is a read-back; a router's `query` is the find verb). On the same contexts:

| | count |
|---|---|
| hand-found mis-attributions moved off their wrong target | **147 of 176** (29 left) |
| tests moved that the reading called correct | 11, all on `read` (its `entity_view` size tests read back after a create) |
| residual error on the top 11, upper bound | 40 of 464 (**~9%**, from 38%) |
| unit tests with an act target | 1,274 of 1,629 (78%) |

Count by function moves accordingly: `read` 60 → 14, `OntologyStore.get` 31 → 11, `outgoing` 23 → 1,
`AuditStore.query` 20 → 6, `_version` 32 → 0; `create` and `update` absorb the read-backs, and `index_vault` (a baseline function,
now allowed when a test imports and calls it) appears at 45.

### 2.3 The structure to keep it visible

| option | verdict | why |
|---|---|---|
| **Generated lineage index** (`just lineage`: contexts run in the container + static act target → `.lineage/index.json`, git-ignored) and a **per-change report**: for each test added or edited in the diff, print its act target, layer, the count of tests already on that target, the members with similarity ≥ 0.7, and whether a scenario reaches it | ✅ | derived, so it cannot drift. This research computed it in 127 s of contexts plus < 10 s of analysis. It answers "is this new test a twin?" when the test is written, which is cheaper than a prune afterwards |
| **AGENTS §2 placement rule, extended**: "a unit test's act target lives in the module its file mirrors; a unit test whose act target is a verb (`routers`, `app`, entrypoints) that a scenario reaches is a scenario row, unless it states a single-call rule." Enforced as a **ratchet**: a check lists unit files that mirror no module and fails only on new ones (135 files in `core/services/routers/bootstrap` on the allowlist today, shrinking; the other folders get their own rule or stay exempt) | ✅ | the rule exists and 75% of the files it addresses break it (135 of 181). Without a check it stays a wish |
| `@pytest.mark.target("routers.entity:EntityRouter.create")` on every test | ❌ | 1,765 hand annotations that drift on the first rename, and the act target is already derivable |
| a naming convention in test names (`test_<function>_…`) | ❌ | names are behaviour sentences on purpose (Beck's desiderata, `testing-strategy.md`). Names do not carry the target, and this would trade readability for something the index gives for free |
| committing the index (`tests/LINEAGE.md`) | ❌ | 1,640 rows rewritten by every change, a merge-conflict generator. Generate it and report it |

## 3. Complexity and side effects (hypothesis 3)

### 3.1 The repo's gate is softer than it looks

| metric | gate | max in `src/` | over the gate by another tool |
|---|---|---|---|
| ruff C901 (mccabe) | 12 | **12** (`query_filter._typed_value`, `graph_store._Filter.compile`) | radon counts boolean operators, which ruff's mccabe does not: **55** functions above 12, 88 above 10. Worst: `services/entity_view.py:62 entity_view` 31, `retrieval.py:278 Retrieval._exact` 26, `retrieval.py:119 page` 23, `retrieval.py:210 _text_page` 23, `graph_indexer.py:202 index_vault` 23 |
| ruff PLR0912 (branches) | 12 | **12** | – |
| ruff PLR0915 (statements) | 50 | **49** (`routers/entity.py:301 EntityRouter.update`), 48 (`index_vault`) | – |

Every cap has a function sitting at it. The code is shaped to the metric, not below it.

### 3.2 The side-effect checker

It is an AST pass by callee name. Categories: fs (`open`, `Path.write_*`/`read_*`/`mkdir`/`unlink`/
`rename`/`glob`/`stat`, `shutil`, `tempfile`, `fcntl`), proc (`subprocess`, `signal`, `os.kill`), net
(`socket`, `httpx`, `urllib`, `uvicorn`), db (`sqlite3`, `execute`/`commit`/`fetch*`), clock (`time.*`,
`datetime.now`, `uuid4`, `secrets.token_*`), env (`os.environ`, `getenv`), and mutation (`self.x =`
outside `__init__`, `self.x.append/add/update/…`, `global`/`nonlocal`).

- 222 of 1,464 functions have at least one detected effect. 14 have 2+ IO kinds and 2 have 3+:
  `bootstrap/jobs/adopt_inbox.py:164 run` (fs, clock, env) and `owner/daemon.py:228
  OwnerDaemon._default_spawn` (fs, proc, clock, self).
- **Blind spot, and it is large:** IO behind an injected collaborator or a shelf library is invisible. The
  delta run (§4) shows `services/jobs/trust.py::jobs_hash`, `TrustStore.grant/revoke/is_trusted` and
  `transport/server_token.py::resolve_server_token` going `io ['fs'] → []` on this branch. The IO did not
  go away. It moved into the shelf (`dir-trust`, `any-file`). A name-based IO count drops every time a
  library is adopted.
- **Fan-out** is the better "mixes concerns" proxy: the distinct collaborators a function calls
  (`self._x.*`, imported callables). Median 2, p90 6, 14 functions ≥ 15. Top: `app.py:213
  build_components` 31, `entity_view` 25, `EntityRouter.create` 24, `EntityRouter.update` 24,
  `index_vault` 24, `VaultEntityStore.create` 21, `Retrieval.page` 20, `GraphRouter.validate_vault` 19.

### 3.3 Correlation (Spearman, computed by hand)

| pair | N | ρ |
|---|---|---|
| radon cc vs unit tests reaching (all functions; unreached count as 0) | 1,464 | +0.26 |
| radon cc vs unit tests reaching (reached functions) | 1,282 | +0.10 |
| statements vs unit tests reaching | 1,282 | +0.09 |
| side effects vs unit tests reaching | 1,282 | −0.05 |
| fan-out vs unit tests reaching | 1,282 | −0.02 |
| cc vs act-target count (act targets) | 280 | +0.18 |
| statements vs act-target count | 280 | +0.20 |
| fan-out vs act-target count | 280 | +0.16 |
| side effects vs act-target count | 280 | +0.05 |
| cc vs mutants generated (≥ 3 mutants) | 252 | +0.54 |
| cc vs stage-A survivors | 252 | +0.41 |
| fan-out vs stage-A survivors | 252 | +0.44 |
| **cc vs stage-A survival *rate*** | 252 | **+0.11** |
| side effects vs survival rate | 252 | +0.01 |

| radon cc | functions | median unit tests reaching | act tests per function | survivors / mutants |
|---|---|---|---|---|
| 1–2 | 829 | 16 | 0.62 | 0.33 |
| 3–5 | 363 | 39 | 0.62 | 0.39 |
| 6–9 | 164 | 37.5 | 1.73 | 0.38 |
| 10–12 | 53 | 60 | 1.79 | 0.34 |
| ≥ 13 | 55 | 62 | **3.73** | 0.50 (6 functions only) |

**Reading, harshly:**

- The survivor correlations (+0.41, +0.44) are **size**: complex functions get more mutants (+0.54), so
  they get more survivors. Per mutant, complexity barely matters (+0.11). Side effects as counted predict
  nothing (+0.01).
- **Survivor-metric bias.** "Stage-A survived" means a mutant on a line the domain's *candidate* unit tests
  cover that those candidates do not kill. The kept set never ran on it, so this is not whole-suite
  survival. It covers 5 domains and 284 functions, and excludes `entities` and `index`, where the worst
  complexity lives (`entity_view`, `retrieval`, `index_vault`: 0 mutants). Treat §3.3's mutant rows as
  indicative only.
- **Where the hypothesis does hold:** functions with cc ≥ 13 draw 6× the act tests of cc 1–2 (3.73 against
  0.62), and the 14 functions with fan-out ≥ 15 draw 216 of 1,323 act tests (16%) from 1% of the
  functions. The relation is not linear. It is a small set of god functions: `EntityRouter.create/update/
  delete`, `ValidationService.validate_entity`, `GraphRouter.validate_vault`, `VaultEntityStore.create`. Splitting them would not delete a test
  by itself. It lets the 105 tests on `create` become tables per concern (placement, validation, links,
  attachments) instead of 105 end-to-end calls through one function.

Worst surviving-mutant functions (stage A, survivors/mutants): `app.py:213 build_components` 111/241
(fan-out 31), `services/discovery.py:137 user_section` 52/82, `services/history_sync.py:540 HistorySync._set`
47/74, `jobsdk/main.py:134 main` 41/67 (7 env reads), `services/discovery.py:414 catalogue_section` 40/52,
`services/audit_middleware.py:92 resolve_call` 37/47.

## 4. A per-change complexity and side-effect check

A prototype was run against `main` (merge-base `34eab230`): 61 changed `src` files, 91 changed functions,
**1.97 s**. It flagged 3:

```
FAIL services/files/attachments.py::prepare             fan-out 12->13 > 12
FAIL services/files/store.py::VaultEntityStore.create   fan-out 20->21 > 12
FAIL services/search/query.py::_related                 cc 9->11 > 10
```

Rule: per function changed against `git merge-base main HEAD`, compute radon-style cc (boolean operators
counted), statements, fan-out and IO kinds on both sides. **Fail only on growth past a threshold**, so the
55 existing offenders pass until they are touched in the wrong direction:

| metric | fail when | why this number |
|---|---|---|
| cc (radon-style) | it rises **and** ends > 10 | 88 functions are above 10 today. Ruff's 12 stays as the absolute ceiling |
| fan-out | it rises **and** ends > 12 | p90 is 6. The 14 functions ≥ 15 are the hotspots of §2.2 |
| IO kinds | the function gains a kind **and** ends with ≥ 2 | a second kind of IO in one function is the mixing that matters |
| statements | report only | ruff PLR0915 already gates at 50 |

| tool | verdict | measured |
|---|---|---|
| **custom delta script** (~90 lines, radon-style cc + fan-out + IO kinds, per function, against the merge-base), in `just check-fast` | ✅ | 1.97 s on 61 files. Per function, delta-aware, exit code. The only option that does all of that |
| radon (`radon cc -j`) | ✅ as the cc engine | full `src` in < 5 s. It counts boolean operators, which closes the ruff gap. It has no delta mode |
| ruff C901 / PLR0912 / PLR0915 | keep, not enough | absolute, and mccabe undercounts (55 functions over 12 by radon pass it). Lowering the ceiling would fail ~88 untouched functions on day one |
| xenon | ❌ | absolute ranks only. `--max-absolute C` already fails 9 blocks (rank D) with no baseline or delta. It is a stricter ruff C901 |
| wily | ❌ | `wily build -n 5` took 55 s in a scratch clone, writes a `.wily/` cache, and works on committed revisions. `wily diff` against the working tree works per function (it showed `runner.py:_user_task_count - → 8`) but has no thresholds. Slow, stateful, and output for humans |
| side effects by callee name | ⚠️ report, never gate alone | blind to IO behind collaborators and the shelf (§3.2). Gate on fan-out, which catches the same mixing without type inference |

### 4.1 Addendum: gate or report, measured on the last 30 commits

Built as `scripts/lineage/check.py` (`just change-report`), with the thresholds above. Against the
merge-base with `main` it prints the same 3 rows as the prototype. Replayed per commit (each commit
against its parent) over the 30 commits ending at `f4d6c69`:

| | count |
|---|---|
| commits touching `src/*.py` | 16 of 30 (the rest are test prunes, docs, bead closes) |
| commits that would have failed the gate | **7 of 16 (44%)**, 19 flags |
| flags on a new helper split out of a god function (`cc 0->11..14`: `_check_set_members`, `_refuse_sets_in_fields`, both `_members`, `_refuse_members_outside_sets`) | 5: false positives, the gate punishes the extraction it wants |
| flags on a god function gaining one collaborator in a bug fix (`EntityRouter.create/update/delete`, `validate_entity`, `VaultEntityStore.create`, `prepare`) | 8 |
| flags on a branchy function growing a branch for a feature (`Predicate.sql`, `compile_where`, `link.iter_links/map_fields`, `GraphRouter.query`, `_related`) | 6 |

**Verdict: report only.** ❌ as a gate: it would have blocked almost half the commits that touch
code, a quarter of its flags are the refactor it asks for, and the rest are +1 steps on functions
everyone already knows are hot, where a bug fix cannot reasonably carry the split. It also sees
nothing inside `just check-container`: the image holds one commit, so merge-base = HEAD. ✅ as a
report read before and after editing a function, next to the test count from `just lineage`;
`--strict` exists for a later ratchet once the god functions are split.

## 5. Ranked actions

| # | action | expected cut | cost | confidence |
|---|---|---|---|---|
| 1 | **`just prune entities`, then `just prune index`.** The `run.py` pipeline never ran on them. The first and `ix` passes were cluster-scoped, run out of tree, on 401 and 164 items. `run.py`'s own `select()`, replayed on this run's contexts: **entities 1,039 candidate items = 828 functions, 7,433 lines; index 508 items = 413 functions, 4,044 lines.** Five-domain rate: 161 deletable of 444 candidates (36%), and 113 of the 161 deleted after the judgement rules (70%, counting the pure-logic cut) | **entities ~100–210 functions, index ~50–100** (half to full rate, × 70%). About 9 lines per function, so ~1,300–2,800 lines | entities owns 1,158 items by majority of covered lines, and its modules (`field_types`, `schema`) are the baseline every test reaches. So many candidates are other domains' tests, and the real rate may sit at the low end. Mutants will run to thousands: history's 1,217 took 66 min, so plan several hours in the container | medium |
| 2 | **Conftest fixtures for the copied setup**: `entity_router` (36 `_setup`, 56 `EntityRouter(`), `_drop`, `c`, `_git`, `_layout`, `_trust`, `_version`. Delete the 21 private `run()` copies | **~320 lines certain** (96 identical copies), up to ~600 with same-name, near-identical bodies (`_setup` alone is 289 lines in 36 files). 0 tests, 0 items | low: mechanical, one folder at a time | high |
| 3 | **Ratchet the placement rule** (§2.3): a check for unit files that mirror no module, allowlisting today's 135, plus the AGENTS §2 sentence on verb-targeting unit tests | 0 now. It stops regrowth: 593 unit tests call scenario-reached verbs today | ~40-line script | high |
| 4 | **Per-change delta check** (§4) in `just check-fast` | 0 now. It stops `EntityRouter.create`-style growth (it caught `VaultEntityStore.create` 20 → 21 on this branch) | ~90-line script, 2 s | high |
| 5 | **Merge the e2e quartet** (§1.1 #1) into one parametrized test, or delete 3 as twins of `tests/usecases/jobs/` scenarios (check with mutation) | −3 functions, ~−120 lines, −3 items if deleted | low | medium |
| 6 | **Parametrize the remaining act-target groups** (§1.1 #2–8 and pairs) | **−~40 functions**, ~−150 lines net (tables cost lines), 0 items | low | high, but it is the smallest lever |
| 7 | **`just lineage` and its per-change report** (§2.3) | 0. It makes items 1, 3 and 6 continuous instead of a campaign | half a day: contexts plus the act-target script | medium |
| 8 | **Split the god functions** (`EntityRouter.create/update/delete`, `ValidationService.validate_entity`, `GraphRouter.validate_vault`, `VaultEntityStore.create`: fan-out 15–24, 202 act tests) by concern, then fold their tests into per-concern tables | unknown. Not measured: splitting deletes no test by itself | high, an OpenSpec change | untested |
| 9 | Owner decision on the 39 tests mutation proved redundant but the ledger kept on judgement (snapshots, surfaces, secrets, git environment; 391 lines) | up to −39 functions and items, −391 lines | one decision | it is a policy call, not a measurement |

Not worth doing: clone-detector gates (jscpd 2.76%, pylint 17 hits), `pytest_generate_tests`, target
markers, or trimming test docstrings (2,749 lines). Docstrings are where a test says why, and lines are not
complexity.
