# Test shape and ownership: helpers, use cases, most-tested functions

Research for openspec `use-case-layer`, after `test-merge-and-complexity.md` (the lineage). Branch
`spike/pytest-bdd`, nothing committed, no file under `src/` or `tests/` changed. Three questions from the
owner, each measured or read:

1. Why does each test helper exist? A perfect suite has none. A helper is either a product flaw, a missing
   shelf tool, a scenario fragment in disguise, or plain space saving.
2. What does a unit test belong to: the function, the use case, or the domain? Is a folder per use case
   (`create_entity/`) right for code or for tests?
3. Why do the most-tested functions draw so many tests, and what code change would merge them?

**Verdicts in one table**

| question | verdict | the number that decides it |
|---|---|---|
| 1. Helpers are mostly symptoms | ✅ **half are**: 325 of 616 file-local helpers, 2,175 of 3,964 lines (55%) | product API 70 (476 L), missing or unused shelf tool 35 (272 L), scenario fragments 129 (1,077 L), shared fixture not used 70 (308 L), `run` copies 21 (42 L); legitimate 291 (1,789 L). 91 helpers copy one that already exists |
| 2a. A unit test belongs to a use case (folder per use case) | ❌ | of the functions a use case reaches beyond server boot, **0 of 70** (create), **2 of 127** (find then read), **0 of 110** (attach) are reached by that use case alone. Only **73 of 1,323** act-targeted unit tests (5.5%) aim at a function exactly one feature reaches |
| 2b. A unit test belongs to its function | ⚠️ as the *subject*, ❌ as the *file* | lineage's "last call" is wrong **60 of 112** times on the four query-shaped hotspots read here. One test file per function would be 280 files |
| 2c. A unit test belongs to a module inside a domain | ✅ | every src function has one domain; the §2 module mirror already says so. It only needs the ratchet (lineage research §2.3) |
| 2d. ADR 0045 | keep, amend one line | its ❌ for code slices is now measured, not argued. Its ✅ for test slices holds for scenarios only; say unit tests mirror modules |
| 3. Most-tested functions | ✅ **readable; half are not hotspots at all** | 176 of 464 attributions (38%) are wrong. 4 of the top 11 barely test themselves (`read` ~3 of 60, `OntologyStore.get` 1 of 31, `GraphStore.outgoing` 0 of 23, `AuditStore.query` 1 of 20). Real code changes in 4: `create`, `update`, `find`, `intro`. The untested cores are `entity_view`, `Retrieval.page`, `query_filter`, `link_resolution`, `text_window` |

## 0. Inputs and method

- **Helper census.** AST over every `.py` in `tests/`: every module-level function that is not `test_*`,
  every class not named `Test*`, every non-test method of a `Test*` class, every fixture. 841 rows,
  6,915 lines. Split by scope:

  | scope | rows | lines | treated as |
  |---|---|---|---|
  | file-local helpers in `test_*.py` | 616 | 3,964 | **the subject of §1** |
  | shared infrastructure (`conftest.py`, `tests/_*.py`, package `__init__`) | 53 | 747 | the fixtures helpers should collapse into |
  | the scenario layer (`tests/usecases/`: 68 step functions, world, hooks) | 103 | 1,038 | the scenario fragments' destination |
  | eval and corpus tooling (`retrieval_eval/`, now `src/evals/retrieval/`; `coldvault/`) | 69 | 1,166 | out of scope: product-adjacent tools, not helpers |

  Each local helper was classified by its body (what it constructs, what it calls, whether it seeds state),
  then sub-classified and spot-read: all of (b), the top 30 of (a) and (c), and a random 45 of (d). The
  classification rules are a throwaway script in the session scratchpad.
- **Ownership.** The coverage contexts of the lineage research (whole suite in the container, 2,401
  passed). Each scenario mapped to its `.feature`; a function counts as reached by a feature when any
  scenario of it runs a body line. Two sets removed: the **baseline** (51 functions more than half of all
  unit tests reach) and **server boot** (301 functions at least 75% of the 38 features reach; at 90% it is
  105). 167 of the 199 scenarios with contexts slug-matched a scenario title; the 32 that did not
  (outlines, renamed titles) are left out, too few to move a 0/2/0 result.
- **Most-tested.** The act targets from the lineage research (`act.json`). Four parallel readers read
  every function and every test aimed at it, whole files, and the features that overlap. Their verdicts are
  §3; numbers are theirs, checked against the lineage counts.

## 1. Why each helper exists

### 1.1 The four causes, counted

| cause | helpers | lines | what deletes them |
|---|---|---|---|
| **(a) the product API is awkward** | **70** | **476** | a product change, named per row below |
| **(b) a shelf testing tool is missing, or exists and is not imported** | **35** | **272** | import or add the shelf piece |
| **(c) setup that is really a scenario fragment** | **129** | **1,077** | Givens that already exist, and the scenario world as a fixture |
| **(d) legitimate space saving** | **291** | **1,789** | keep |
| (a′) a shared fixture exists and was not used: `init_and_build`/`build_components`/store `open` with one argument changed, routers built by hand | 70 | 308 | the `components`/`vault` fixtures with `indirect` parameters |
| `run` copies (counted alone, they match no cause) | 21 | 42 | `tests/_helpers.py:27 run` |
| *cross-cut: a copy of a shared helper that already exists (overlaps the rows above)* | *91* | *≥ 245* | *import it* |

The copies cut across (a)–(d). They are the harshest finding: the fix already exists in the repo and was
not found. `run` is the precedent: its docstring says it "existed as 28 byte-identical private copies
before it existed once", and 21 came back.

| copy | count | lines | the shared one |
|---|---|---|---|
| `run` = `asyncio.run` | 21 | 42 | `tests/_helpers.py:27 run` |
| `_version` = `run(router.read(ref=…)).meta.version` | 15 | 38 | `tests/_helpers.py latest` |
| `_git` = `subprocess.run(["git", "-C", …])` | 10 | 20 | `git_porcelain.testing.git` (shelf, shipped 2026-10-10) |
| `_write` = `mkdir(parents=True)` + `write_text` | 14 | 52 | `Vault.write` (`tests/conftest.py`) |
| `c` / `_components` = one `init_and_build(...)` line | 24 | 56 | the `components` fixture (`tests/conftest.py:185`) |
| `structured` / result readers | 4 | 19 | `tests/_helpers.py structured`, `mcp_steps.result_of` |
| `_drop` (stage a file for `attach`) | 3+ identical | 18+ | the `a local file "{name}" containing:` Given's helper (`tests/usecases/steps/world.py:62`) |

### 1.2 (a) The product API is awkward: 70 helpers, 476 lines

| API | helpers | lines | why tests wrap it | the product change that deletes the helper |
|---|---|---|---|---|
| `EntityRouter(vault_root, ontology, validation, graph, instance)` (`src/a2kay/routers/entity.py:135`) | 39 | 331 | `validation` is required, and **75 of 124** `ValidationService(` calls in `tests/` are exactly `ValidationService(schemas=ontology, ref_resolver=graph)`. `EntityRouter(` is built by hand 56 times | default it: `validation or ValidationService(schemas=ontology, ref_resolver=graph)`. `AdminRouter` already does (`routers/admin.py:162`). Same for `VaultEntityStore(` (4 helpers, 28 L) and the `ValidationService`-only builders (12, 79 L). Then one `Vault.entity_router()` in `conftest.py` replaces the 36 `_setup` copies |
| `update(..., version=)` needs the current version | 15 | 38 | optimistic concurrency, on purpose | ❌ no product change: the friction is the contract. The helpers go by importing `latest` |

Top rows: `routers/entity/test_entity_events.py:20 _router` (16 L), `routers/entity/test_entity_write_distilled.py:60
_router` (18 L), `routers/entity/test_reads_never_gated.py:27 _entity` (13 L, rebuilds `build_vault` by hand),
`services/entity/test_field_type_validation.py:15/78/111 _svc*` (51 L, three validation builders in one file),
`routers/test_composition_emit.py:24 _setup`, `routers/entity/test_entity_router.py:23 _setup`.

**(a′), a test-infrastructure cause rather than a product one:** 70 more helpers (308 L) call
`init_and_build`, `build_components` or a store's `open` with one parameter changed, or build
`GraphRouter`/`AdminRouter`/`MetaRouter` by hand (10, 62 L; same `validation` threading, so the §1.2 default
helps them too). The `components` and `vault` fixtures exist and take `indirect` parameters; the helpers
predate them or did not find them.

### 1.3 (b) A shelf testing tool is missing or not imported: 35 helpers, 272 lines

| helper | count | lines | the shelf home | status |
|---|---|---|---|---|
| `_git(cwd, *args)` | 10 | 20 | `git_porcelain.testing.git` | **exists**. Pure import |
| in-memory MCP calls: tool list, tool input schemas, resource read, call-and-unwrap (`routers/writes/test_write_values_fit.py:31 World` 65 L, `test_mcp_resources.py:43 _read`, `routers/entity/test_wire_type_param.py:25 _schemas`, `test_file_path_same_host_gate.py:35 _schemas`, `mcp/test_error_text_carries_details.py:22 _call`, `test_owner_bridge_e2e.py:43 _create`, `test_serve_shared_e2e.py:37 _create`, …) | 18 | 178 | `mcp-steps` (`McpSessions`, `result_of`, `refusal_of` exist) | **partly exists**. Add `tool_schemas()` and `read_resource()` to `McpSessions`; the scenario world already has both (`tests/usecases/conftest.py` `Agent.tool_list`, `Agent.read_resource`) |
| fake clocks (`services/history/test_history_sync.py:58`, `test_asks.py:141`, `test_client_bridge.py:101`, `test_owner_daemon.py:147 MutClock`; the scenario `Clock` is a fifth) | 4 (+1) | 29 (+10) | `due-schedule.testing` (the package that computes due times; no clock package exists, and ADR 0047's amendment says the nearest package takes it) | missing. Count is 5 with the world's: past the rule of three |
| `_StubLLM` (`services/jobs/test_profile_regen.py:32`) | 1 | 13 | `anyllm.testing` | missing; count 1, shelve when a second appears |
| `_Counting` embedder (`services/search/test_embed_order_and_cache.py:27`) | 1 | 7 | `anyembed.testing`, beside `HashEmbedder` | missing; count 1 |
| `FakeProc` (`test_owner_daemon.py:23`) | 1 | 25 | `any-proc.testing` | missing; count 1 |

Not (b): 9 doubles of a2kay's own ports (`_FakeSpoke`, `_FakeRouter`, `_StubSpawner`,
`_RecordingRegistry`, `_StubResolver`, the audit `_Stub`; 139 L). They fake a2kay interfaces, so they stay
in a2kay and count as (d).

### 1.4 (c) Scenario fragments: 129 helpers, 1,077 lines

| fragment | helpers | lines | the Given that already says it |
|---|---|---|---|
| entities seeded through the verbs (`core/test_cursor.py:51 _setup`, `mcp/test_every_error_is_catalogued.py:34 c`, `routers/writes/test_links_as_values.py:25 World` 68 L, `services/validation/test_result_invariants.py:113 shared` 33 L, `services/jobs/test_match_evidence.py:29 _World` 32 L) | 54 | 501 | `a {type} "{title}" with id "{id}" and body:`, `an {type} "{title}" with:` (`tests/usecases/steps/world.py:44,56`) |
| files written into the vault by hand (`routers/admin/test_doctor.py:28 _vault`, `routers/entity/test_entity_raw_attachments.py:378 _hand_edit`, `routers/admin/test_doctor_content.py:24`) | 46 | 283 | `the owner puts the file "{path}" in the vault containing:` (16 uses in features) |
| files staged for `attach` (`_drop` ×6, `routers/admin/test_admin_verify_attachments.py:34 _vault`) | 17 | 173 | `a local file "{name}" containing:` (`world.py:62`) |
| graph rows by hand (`services/graph/test_graph_store.py:145,287`, `services/jobs/test_job_reads.py:40`) | 6 | 91 | none: these are store-level unit Givens. Keep as file fixtures, (d) in spirit |
| other (`_reconcile`, `_attach`, `_full`) | 6 | 29 | — |

**How composition works in pytest-bdd, and what it cannot do:**

- **No scenario calls another scenario.** pytest-bdd has no "include" or "given scenario X". Composing
  scenarios means sharing *Givens*, not chaining scenarios. The owner's "reuse parts of scenarios" is
  exactly that, and it already exists.
- **Background** is in use: **38 of 39** features have one. It is the per-feature shared Given.
- **Step reuse**: one step, many features. `a project "X" with id "X" and body:` is used 31 times. This is
  the vocabulary rule of ADR 0047 doing its job.
- **Fixtures behind steps**: every step reads and writes the `agent` fixture (`tests/usecases/conftest.py:381`),
  the scenario world. **That fixture is a plain pytest fixture.** A unit test can request it and call
  `agent.ok("create", {...})`, `agent.entity(ref)`, `agent.local_file(name)` with no Gherkin. This is the
  single move that deletes most of (c): the Given logic is written once, in the world, and both layers use
  it.
- **Scenario Outlines** (`Examples:`): **0 uses**. They are the Gherkin form of `parametrize`. Use them
  where a feature has 3+ scenarios differing only in a value (refusal codes, enum values); do not use them
  to drag unit tables into features.
- `target_fixture` (a Given returning a fixture): 0 uses, and not needed while the world is one object.

What does not move: a unit test of a single-call rule still sets up its own small world. The test is
whether the helper *seeds a vault through the verbs or the disk*. If it does, the world does it already.

### 1.5 (d) Legitimate: 291 helpers, 1,789 lines

| kind | helpers | lines | verdict |
|---|---|---|---|
| data and literals (expected tables, payloads, bodies) | 92 | 386 | ✅ keep |
| extract or build one value (`_refs`, `_findings`, `_targets`) | 109 | 653 | ✅ keep; 9 `_refs` and 4 `_findings` copies differ in type, not worth sharing |
| assertion helpers | 18 | 125 | ✅ keep |
| kinds by hand (`EntityType(...)`, `_schemas` ×12, 107 L) | 16 | 155 | ✅ keep; `EntityType.model_validate` from YAML would not be shorter |
| `run(router.verb(...))` one-liners | 11 | 24 | ✅ keep; the cost of async verbs without pytest-asyncio, which §2 chose |
| local doubles of a2kay ports | 21 | 362 | ✅ keep |
| git queries (`_files`, `_count`, `_status`, `_trailers`) | 16 | 51 | ✅ keep, but they wrap `_git` copies (§1.1) |
| records and data classes | 8 | 33 | ✅ keep |

**Reading, harshly:** the owner's premise holds for half the helpers: 325 of 616 (a, a′, b, c and the
`run` copies), **55% of the lines** (2,175 of 3,964). It fails for the rest: a test
that needs an expected table, a fake of an a2kay port or a value extractor is not imperfect, and a suite
with zero helpers would inline 1,789 lines into test bodies. "No helpers" is the wrong target; "no helper
that seeds a vault, builds a router, or copies a shared one" is the right one.

## 2. Ownership: what a unit test is about

### 2.1 Options

| option | what a test file is | verdict | reason |
|---|---|---|---|
| **mirror the src module, inside its domain** (AGENTS §2 today, ADR 0045 target layout) | `tests/<domain>/<module>/test_<module>.py` once code moves; `tests/<src path>/test_<module>.py` before | ✅ | one home per test, derivable from the act target. Followed by 46 of 181 files: the rule is right and unenforced |
| mirror the function (one file or folder per function) | `test_entity_router_create.py` | ❌ | 280 act targets → 280 files; the hotspot file would still hold 105 tests. Worse: "last call" is the subject only for pure functions. On the query-shaped hotspots it is wrong **60 of 112** times (§3) |
| the use case / goal (`create_entity/` holding every test about creating) | a folder per feature | ❌ for unit tests, ✅ for scenarios | §2.2: a use case owns 0–2% of the functions it reaches. 573 of 1,323 unit tests aim at a function two or more features share, 429 at server boot, 248 at a function no feature reaches. Only 73 (5.5%) have one use-case home |
| the domain only (`tests/entities/…` flat) | a domain folder | ⚠️ as the top level, ❌ alone | the domain is the right first split (ADR 0045), but 604 unit tests target `entities`; one flat folder hides the module a test is about |
| vertical slices for code too (package by feature, Bogard) | `src/a2kay/create_entity/` holding its handler, validation, placement | ❌ | §2.2: of create's 70 non-boot functions, 69 are reached by ≥ 5 features. The slice would hold a handler and import everything else from a shared core |

### 2.2 The three use cases, measured

Per feature: functions reached beyond the baseline (51) and server boot (301).

| use case | feature | scenarios | functions | reached by this feature alone | reached by ≥ 5 features | where they live |
|---|---|---|---|---|---|---|
| create an entity | `entities/capture_a_thought.feature` | 5 | 70 | **0** | 69 | services 48, core 13, routers 5, wire 2, mcp 2 |
| find then read | `index/find_then_read.feature` | 6 | 127 | **2** (`SearchStore.lex`, `nodes_prefixed`) | 97 | services 101, core 17, routers 5 |
| attach a file | `attachments/attach_a_file.feature` | 8 | 110 | **0** | 97 | services 60, core 24, routers 22 |

Among the three only: 195 functions, 137 in one, 4 in two, **54 in all three** (`EntityRouter.read`,
`GraphRouter.query`, `Retrieval._rows`, `addressing.resolve`, `query_filter.compile_where`,
`FindPage`/`EntityRead` wire models…). Every use case reads, so every use case reaches the read path; every
create scenario calls `find` to check.

Unit tests a per-use-case folder could own, by act target:

| use case | on its own functions | on functions shared with the other two | on server boot (all 38) |
|---|---|---|---|
| create | 2 | 135 | 429, shared by every slice |
| find then read | 8 | 146 | |
| attach | 72 (`update` 32, `attachment` 24) | 146 | |

`attach` looks ownable only against the other two; against all 38 features `update` and `attachment` are
reached by many more. Across the suite, the feature fan-in of the 646 non-boot functions is: 125 reached by
one feature, 521 by two or more, 102 by ten or more.

**Where shared functions would live in a sliced layout:** in a `shared/` (or "core") package holding
~95% of the code, with slices of 1–3 files each. That is the layered layout with a new name. Bogard's
slices assume handlers share little; here they share the model, the read path and the write path.

Caveat on the unit-test columns: they use act targets, which §3.1 finds wrong 38% of the time on the
hotspots. The error runs one way: mis-attributed tests resolve to `create`, `update` or a verb read back
after one, all reached by many features. So the real one-home share is at most 5.5%, not more.

Caveat: features reach more than their goal because their Givens create entities. That is not noise; a
use case in this product *is* composed of the write and read paths, which is why slicing fails.

### 2.3 ADR 0045

Keep the decision. Two edits, both one line:

- the "Vertical slices" row: replace "Slices should share little, but here find and write share 45
  edges" with the measured number: create, find-then-read and attach reach 0, 2 and 0 functions alone,
  out of 70, 127 and 110.
- its "✅ for tests" means scenarios. Add: unit tests mirror a module inside its domain, never a use case
  (5.5% of unit tests have one use-case home).

The owner's idea survives at the scenario layer, where it already is: one `.feature` per goal is a
use-case folder. It does not survive one level down.

## 3. The most-tested functions, read

Top 10 by act-target count, plus `AuditStore.query` (11th, 20) because ties made the list ragged.
`routers/entity.py::_version` (32) is not a function anyone tests: it is a lineage artefact. Test files
define a local `_version` helper with the same name as a private src function, and the act-target script
matched the name. Those 32 tests belong to `update` (§3.5).

| # | function | tests | own logic tested | mis-attributed | verdict in one line | code change | after | effort |
|---|---|---|---|---|---|---|---|---|
| 1 | `EntityRouter.create` `routers/entity.py:200` | 105 | ~24 | 20 | the only public door to placement, validation, link resolution and companion emission; ~61 test a collaborator through it, ~55 are input shapes of one rule | extract `normalize_create` (pure, :215–227), `create_dedupe.first_create` (:242, :672), `write_admission.admit_create` (:235–239); create keeps ~15 statements | ~32 at the verb + tables below; ~52 functions overall; ~−300 L | 1.5–2 d, medium |
| 2 | `EntityRouter.read` `routers/entity.py:177` | 60 | ~3 | **37** | 9 statements over `services/entity_view.py` (285 lines, **no direct test**); 37 tests read back after an update (18), create (11), delete (4); 19 test `entity_view` through the verb (`test_read_size.py` ×13) | ❌ none in `read`; `tests/services/test_entity_view.py` over `MemoryEntityStore`, which needs a `GraphReads` fake first | ~9 tests or tables; 12 deleted as scenario twins; 37 re-targeted | 0.5–1 d, low |
| 3 | `GraphRouter.query` (`find`) `routers/graph.py:220` | 51 | 1 | 4 | a pass-through over `Retrieval.page` and `query_filter`, which have **no direct test** (`compile_where`, `Retrieval(` never appear in `tests/`) | split `resolve_scope(schemas, args, visibility)` out of `Retrieval.page` :152–171; `RowDecorator` for `_rows`/`_shown`/`_neighbours`/`_owners` (retrieval.py:399–530) | 22 (+4 re-targeted); 4 deleted as scenario twins | tables 0.5 d, decorator 1–2 d; medium (cursor fingerprint) |
| 4 | `ValidationService.validate_entity` `services/validation.py:901` | 35 | most | 7 | the right facade over 8 private checks; tests are rows of single checks | ❌ none; a per-check registry would add test seams, not remove tests | 18 | 2 h, low |
| 5 | `EntityRouter.update` `routers/entity.py:301` | 32 + 29 (+18 from `read`) | 27 | 3 of the `_version` 32 | at the 50-statement cap; 34 test collaborators through it (attach rules and LFS 14, link resolve and anchor 10, moves 5); ~15 are pure argument checks that each pay for a full vault | extract a pure `plan_update(...) -> UpdatePlan` into `core/update_plan.py` (from `_body_change`, `_patch_in`, `_refuse_sets_in_fields`, `_without_nulls`, `_refuse_line_break`) and `_move` (:379–382) | 61 → ~32 at the verb + 4 tables; attach rules move to `tests/services/validation/test_attachment_rules.py`; 4 twins and 1 signature test deleted | 1.5–2 d, medium (error precedence) |
| 6 | `OntologyStore.get` `services/ontology_store.py:153` | 31 | **1** | **30** | a one-line getter used as the assertion read after pack install (11), upsert→load round trip (8), comment preservation (2), load expansion (4) | ❌ none | 15 (pack content 11 → 2 tables with a module-scoped install; round trip 8 → 2) | 2 h, low |
| 7 | `MetaRouter.intro` `routers/meta.py:70` | 28 | 4 | 2 | each section is already a `discovery` function; 7 tests repeat `tests/services/test_discovery_*` exactly, 2 repeat `get_oriented_in_an_unseen_vault` | replace the if-chain in `_manifest` (meta.py:92–113) with `SECTION_BUILDERS` | 4 at the verb; 9 → 7 move down to `discovery`; 7 deleted | 0.5 d, low |
| 8 | `EntityRouter.attachment` `routers/entity.py:482` | 24 | 3 | 2 | copied across three files (bytes by name ×3, path escape ×2, `format=link` ×2); selection logic is the store's; `text_window` (`core/vault/attachments.py:127`) is pure with no direct test | extract `_attachment_args(format_, lines)`; selection table in `test_attachment_rules.py` against both stores; `text_window` table | ~7 at the verb + 3 tables; 6 cross-file copies, 2 twins deleted | 0.5 d, low |
| 9 | `GraphStore.outgoing` `services/graph_store.py:1257` | 23 | **0** | **23** | a one-line edge filter used to read what `index_vault` wrote; the real subjects are the frontmatter→edge mapping (5), statement reification (5), promotion (2) | ❌ none | 16; `test_graph_indexer.py` 12 → 6 | 1.5 h, low–medium |
| 10 | `validate_type_definition` `core/meta_schema.py:145` | 23 | 23 | 0 | correctly attributed; 19 are accept/refuse rows of one contract written as single tests; 3 pack sweeps repeat `:131` | ❌ none; the rule list is already a registry | 12 (`test_meta_schema.py` 14 → 4: accept table, refuse table, all-packs, one pack lint) | 1.5 h, low |
| 11 | `AuditStore.query` `services/audit_store.py:105` | 20 | **1** | **19** | the assertion read of the audit middleware, sessions, consent and resources; `since`/`until`/`limit`/early stop across rotated files have **no** test | ❌ none (at most `_matches(entry, **filters)`) | +1 table test; 3 deleted as twins of `two_sessions_share_one_server` and `connect_an_mcp_client` | 1 h, none |

### 3.1 What the reading says about the lineage

- **"Last call" is a poor act-target proxy for queries.** Wrong 60 of 112 times on `get`, `outgoing` and
  `validate_entity`; 19 of 20 on `AuditStore.query`; 20 of 105 on `create`. It holds for pure functions
  whose return value is the assertion. A better rule: the last product call that **changes state before
  the first `assert`**, skipping getters and names that collide with test-local helpers. The lineage index
  (`test-merge-and-complexity.md` §2.3) must use that rule before it ranks anything.
- **High test count has two opposite causes.** God functions (`create`, `update`) draw tests because they
  are the only door to collaborators that have no tests of their own (`services/link_resolution.py`,
  `Retrieval.page`, `query_filter`). Getters (`get`, `outgoing`, `AuditStore.query`) draw tests because
  they are how a test looks. Only the first kind wants a code change.
- **Hotspots hide gaps.** Three of the top 11 have one or zero tests of their own, and `find`'s real logic
  (`compile_where`, `Retrieval`) has none. Count ranks attention; it does not rank redundancy.

### 3.2 Found while reading

- **Possible bug, `update` (`routers/entity.py:359–362`).** The comment says `version` "is checked first",
  but `_require_version` runs after the input refusals at :352 and :355. A stale write with a bad value gets
  `invalid_argument`, not `version_conflict`. Either the comment or the order is wrong; `error_catalogue`
  tests and `edit_one_section` scenarios pin the precedence, so decide before `plan_update`.
- **API wart:** `update(version: str)` has no default even with `force=True`, while `delete` takes
  `version: str | None = None`. Make them match.
- **The `version` requirement is not the problem.** ~66 of ~79 update tests read the entity in Arrange only
  for its version; 14 copies of the lookup exist while `tests/_helpers.py latest` is imported by only 4 files.
  That is a fixture problem (§1.1), not a product one.
- **Weak tests:** `routers/entity/test_reads_never_gated.py:55` is named for a refusal and asserts a success;
  `routers/entity/test_entity_wire_mapping.py:90` and `routers/entity/test_entity_router.py:201` test Python's own
  keyword `TypeError`, which the type checker already enforces.

**Top 11 in sum:** 464 act-attributed tests (counting the 32 on `_version`); **176 of them (38%) are mis-attributed**; reading puts the
same behaviour in ~200 test functions and tables, with ~47 deleted as scenario twins or cross-file copies.

## 4. Ranked actions

| # | action | cut | cost | confidence |
|---|---|---|---|---|
| 1 | **Expose the scenario world as the unit tests' fixture.** Unit tests that seed a vault request `agent` (or a slimmer `world` without the MCP sessions) and use its Given methods | up to 129 helpers, ~1,077 L (§1.4), and the 18 MCP-call helpers (178 L) | 1 d for the fixture split; then one file at a time | medium: the world builds a served vault; a unit test that wanted a bare router pays ~0.3 s |
| 2 | **Delete the 91 copies of existing helpers** (`run`, `latest`, `git_porcelain.testing.git`, `Vault.write`, `components`, `structured`) | 91 helpers, ≥ 245 L, 0 tests | 2 h, mechanical | high |
| 3 | **Default `validation` in `EntityRouter` and `VaultEntityStore`** as `AdminRouter` does, plus `Vault.entity_router()` in `conftest.py` | 55 helpers, ~438 L; 36 `_setup` copies | 0.5 d: product one-liner, then the sweep | high |
| 4 | **Fix the lineage act-target rule** (last state-changing call before the first assert; skip getters and name collisions) before using counts again | 0 now; it corrects ~110 mis-attributions in the top 11 alone | 2 h in the throwaway script, then in `just lineage` | high |
| 5 | **Tables where the reading found rows** (`validate_entity`, `OntologyStore.get`, `outgoing`, `validate_type_definition`, `AuditStore.query`) | ~132 → ~61 functions | ~8 h total, low risk | high |
| 6 | **`intro`: `SECTION_BUILDERS`, move 9 tests down, delete 7 twins** | 28 → 4 at the verb | 0.5 d | high |
| 7 | **`find`: `resolve_scope` + `RowDecorator`, direct tests for `Retrieval` and `query_filter`** | 51 → 22 | 1.5–2.5 d | medium |
| 8 | **`create`: `normalize_create`, `first_create`, `admit_create`; direct tests for `link_resolution`** | 105 → ~32 at the verb, ~52 overall, ~−300 L | 1.5–2 d, an OpenSpec change | medium |
| 9 | **`update`: settle the version-check order, then `plan_update`; `read`/`attachment`: `entity_view` and `text_window` tests, attachment selection table** | update 61 → ~32 + 4 tables; read 23 → ~9; attachment 24 → ~7 + 3 tables | 2.5–3.5 d | medium |
| 10 | **ADR 0045: two one-line amendments** (§2.3) | 0 | 15 min | high |
| 11 | **Shelve the fake clock in `due-schedule.testing`; add `tool_schemas`/`read_resource` to `mcp_steps.McpSessions`** | 5 clocks (39 L), part of the 18 MCP helpers | 2 h in the shelf | medium |

Not worth doing: a folder per use case for unit tests or for code (§2); one test file per function; a
`target` marker per test; a per-check registry in `ValidationService`; Scenario Outlines for unit-level
tables; chasing zero helpers (§1.5).
