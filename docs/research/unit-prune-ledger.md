# Unit-test prune ledger: the `entities` domain and the eight duplicate clusters

openspec `use-case-layer` §3b, first pass. The scope is the `entities` domain (ADR 0045) and the eight
duplicate clusters of `testing-strategy.md` §4.2, wherever they live. Branch `spike/pytest-bdd`. Nothing
is committed: the 25 modified and 2 deleted files under `tests/` (see `git status`) are the whole change, and `git checkout --` on them restores every test. Another session was editing other files under `tests/` in the same worktree, so do not check out the whole folder.

## Totals

| | tests (collected items) | test time, serial | wall time of the 27 touched files, serial |
|---|---|---|---|
| before | 401 | 65.7 s | 77.9 s |
| after | 344 | 48.2 s | 58.3 s |
| removed | **57** (52 functions; 2 files emptied) | **9.6 s** (the deleted tests' own durations) | 19.6 s |

Merged: 2 assertions folded into a kept test (rows marked MERGE). Kept after evidence: 4 candidates (see
"Kept").

Durations come from `pytest --durations=0 --durations-min=0 -p no:xdist` on the touched files before
(an untouched copy of the tree, its own venv) and after (the worktree). The headline is 9.6 s, the
sum of the deleted tests' own times in the before run. The before/after totals were measured in two
venvs while another session was loading the machine, so their differences (17.5 s, 19.6 s) carry that
noise. Test time is the sum of setup, call and teardown. Wall time
also counts collection and imports.

## Method

1. **Candidate filter.** Per-test coverage contexts (`--cov-context=test`) over the candidate files and
   the `entities`, `surface` and `index` scenarios. Coverage shows only which tests *could* be duplicates.
   447 of 524 unit tests had all their lines covered by the scenarios and the other tests, so coverage
   alone could not decide anything.
2. **Proof by mutation.** mutmut 3.8 ran in a throwaway copy of the tree with its own venv, outside the
   repo; `pyproject.toml` was not changed. Settings: `-p no:xdist`, `mutate_only_covered_lines` and
   `only_mutate` restricted to the modules each cluster targets.
   - *Generate.* Mutants are made only on lines the candidate tests cover. The candidates run alone, and
     the mutants they kill are set **K**.
   - *Kept run.* The kept selection runs on K with the candidates `--deselect`ed (checked with
     `--collect-only`: 17 items deselected for c1, 5 for c2, whole files included). The kept selection is
     the candidates' own files, the related unit files, and the `entities`, `surface` and `index`
     scenarios. The surviving-mutant set grows exactly when some mutant in K survives this run.
     A mutant the candidates do not kill cannot be lost by deleting them.
   - A smaller kept selection than the whole suite is conservative: it can only make a test look unique.
   - *Verify the final set.* After a cluster lost mutants, the tests that killed them were kept. The run
     was repeated with only the tests actually deleted (`c3f`, `c4f`, `c5f`, `w2f`), and it lost nothing.
3. **The method detects loss.** Three clusters lost mutants on the first run. That is how the four kept
   tests were found. Each was confirmed by running the kept selection against the single mutant
   (`MUTANT_UNDER_TEST`), which passed with the mutant live.

| cluster | mutated modules | mutants | K (killed by candidates) | K killed by kept, after deleting |
|---|---|---|---|---|
| c1 stale `if_version` | `routers/entity.py`, `core/version.py`, `services/entity_store.py` | 422 | 220 | 220 |
| c2 eight tools | `verb_derivation.py`, `mcp/server.py`, `routers/_base.py` | 171 | 58 | 58 |
| c3 unknown type | `ontology_store.py`, `mcp/resources.py`, `files/placement.py`, `query_filter.py`, `routers/meta.py`, `discovery.py` | 161 | 89 | 87, then 89 with 1 kept (c3f) |
| c3b unknown type at the create call sites | `routers/_entity_helpers.py`, `files/store.py` | 42 | 12 | 12 |
| c4 ambiguous name | `addressing.py`, `graph_store.py`, `validation.py`, `routers/_entity_helpers.py` | 848 | 500 | 496, then 500 with 1 kept (c4f) |
| c5 slug-named kind | `files/store.py`, `files/placement.py`, `core/slug.py`, `routers/entity.py` | 473 | 304 | 300, then 304 with 1 kept (c5f) |
| c6 enum | `validation.py`, `core/field_types.py` | 409 | 201 | 201 |
| c7 graph parent/backlinks/contains | `routers/graph.py`, `graph_store.py` | 713 | 463 | 463 |
| c8 folder id wins | `files/identity.py`, `graph_indexer.py` | 372 | 168 | 168 |
| w2 tests twinned by a scenario | `routers/entity.py`, `files/store.py`, `validation.py`, `files/placement.py` | 1067 | 623 | 617, then 623 with 1 kept (w2f) |

## Deleted and merged, per test

Verdicts: **DUP** means another kept test or scenario asserts the same behaviour at an equal or higher
level. **MERGE** means the assertion that was unique moved into the kept test. "Mutation" in the tables
means every mutant in K for that cluster was killed by the kept selection.

### c1 stale `if_version` refused with the current entity

Keeper: `test_error_catalogue_scenarios.py::test_a_stale_write_is_refused_with_the_current_entity[update|delete|reparent]`.
It asserts code, retryable, the exact `details` keys, `current`, and no side file. Scenarios:
`fix_a_stale_write.feature` (stale update and re-apply, forced write, stale delete `@bug:a2kay-p0h0.21`,
move makes the version stale `@bug:a2kay-p0h0.83`). Read-model equality is kept by
`test_entity_wire_mapping.py::test_a_version_conflict_carries_the_current_entity_in_the_reads_shape`.
Store-level checks are kept by `test_entity_store.py`, whose memory adapter has its own conflict code.

| test | verdict | covered by | mutation |
|---|---|---|---|
| `routers/test_if_version_is_one_check.py` (whole file, 8 items: stale ×3, force ×3, matching ×2) | DUP + MERGE | catalogue keeper ×3 verbs. Its one unique assertion, `kind == "policy"`, was folded into the keeper. Force: scenario "A forced write…". Matching version: every scenario update/delete. | 220/220 |
| `test_first_light.py::test_a_stale_version_is_refused_with_the_current_entity` | DUP | keeper and scenario. The version is a content hash, so an outside file edit takes the same path as a session's write (coverage: same lines). | 220/220 |
| `routers/test_update_sets.py::test_a_stale_update_is_refused_with_the_current_entity` | DUP | keeper [update] | 220/220 |
| `routers/test_update_sets.py::test_force_skips_the_comparison` | DUP | scenario "A forced write overwrites…" | 220/220 |
| `routers/test_reparent_by_update.py::test_a_stale_version_on_a_parent_only_update_is_a_conflict` | DUP | keeper [reparent] (its file-unchanged check covers the move) | 220/220 |
| `routers/test_entity_router.py::test_update_with_stale_if_version_conflicts` | DUP | keeper [update] | 220/220 |
| `routers/test_entity_router.py::test_update_with_matching_if_version_succeeds` | DUP | every scenario update | 220/220 |
| `routers/test_update_edits_body.py::test_a_stale_version_is_a_conflict_before_any_edit` | DUP | keeper. The conflict-before-edit ordering left no mutant only it kills. | 220/220 |
| `routers/test_ui_needs.py::test_a_conflict_carries_the_read_model` | DUP | `test_entity_wire_mapping…in_the_reads_shape` (same equality assertion) | 220/220 |
| `test_error_catalogue_scenarios.py::test_retrying_with_the_current_version_succeeds` | DUP | scenario "A stale update is refused … succeeds when re-applied onto it" | 220/220 |

### c2 MCP surface is exactly eight tools

Keeper: `contracts/test_mcp_tool_list.py::test_exactly_the_eight_tools` and `…_is_the_committed_snapshot`
(the served `list_tools()`).

| test | verdict | covered by | mutation |
|---|---|---|---|
| `test_fastmcp_server.py::test_mcp_surface_is_exactly_the_frozen_eight` | DUP | contract `test_exactly_the_eight_tools` (identical: the in-memory Client `list_tools()`) | 58/58 |
| `test_mcp_surface_invariant.py::test_mcp_surface_is_exactly_the_lean_eight` | DUP | contract and snapshot | 58/58 |
| `routers/test_mcp_surface.py` (whole file, 3 tests) | DUP | `test_mcp_surface_invariant.py` (operator verbs off MCP, removed verbs gone, same leaves through `verb_derivation`) and the contract snapshot | 58/58 |

Limit: mutmut does not mutate decorator arguments (`surfaces=(...)`). A re-exposed verb is caught by the
kept contract and snapshot by construction, not by mutation.

### c3 unknown type refused

Kept tests: `test_self_correcting_errors.py::test_require_type_raises_unknown_type_with_registered_set`
(the one helper), `test_mcp_resources.py::test_unknown_type_resource_raises`, and the scenarios
"A kind that does not exist is refused" (intro) and "…browses resources…" (`kay://entity/starship`).

| test | verdict | covered by | mutation |
|---|---|---|---|
| `routers/test_meta_router.py::test_an_unknown_kind_is_refused` | DUP | scenario intro `{"kind": "starship"}`. The registered set comes from `require_type`. | 89/89 (c3f) |
| `test_mcp_resources.py::test_browse_unknown_type_raises` | DUP | scenario resource `kay://entity/starship` | 89/89 (c3f) |
| `services/test_entity_reader.py::test_unknown_type_raises_unknown_type` | DUP | `test_mcp_resources…test_unknown_type_resource_raises` (same function, one level up) | 89/89 (c3f) |
| `test_self_correcting_errors.py::test_ontology_store_get_unknown_type_lists_registered` | DUP | `require_type` test (`get` delegates) | 89/89 (c3f) |
| `test_self_correcting_errors.py::test_create_unregistered_type_raises_unknown_type` | DUP | `require_type` test, and every create through `_entity_helpers`/`store` | 12/12 (c3b, the call sites) |

### c4 ambiguous name refused with candidates

Kept tests: `routers/test_links_as_values.py` (update of a link field, ambiguous mention),
`test_wire_v2_scenarios.py::test_a_name_several_entities_answer_to_is_ambiguous`, and the scenario
"A name two entities answer to is refused with both of them" (read).

| test | verdict | covered by | mutation |
|---|---|---|---|
| `routers/test_write_values_fit.py::test_an_ambiguous_name_is_refused_with_candidates` | DUP | `test_links_as_values` update of an ambiguous link field (same router path, candidates asserted) | 500/500 (c4f) |
| `routers/test_links_as_values.py::test_an_ambiguous_create_writes_nothing` | DUP | the same resolution path. Nothing-written is also asserted on update. | 500/500 (c4f) |
| `services/test_graph_store.py::test_resolve_returns_candidates_when_ambiguous` | DUP | read scenario and router tests over the same `resolve` | 500/500 (c4f) |

### c5 slug-named kind: id from the title

| test | verdict | covered by | mutation |
|---|---|---|---|
| `routers/test_entity_router.py::test_a_slug_named_create_with_only_a_title_takes_its_id_from_the_title` | DUP | scenario "A deleted name is never given to a new entity" (`@bug:a2kay-p0h0.86`): a signal, a slug-named kind, created by its title alone | 304/304 (c5f) |
| `routers/test_entity_router.py::test_a_slug_named_create_with_nothing_to_name_it_by_is_refused` | DUP | `test_error_catalogue_scenarios::test_a_slug_named_create_with_nothing_to_name_it_by` (identical input, asserts details) plus the kept store test (asserts the message) | 304/304 (c5f) |
| `routers/test_entity_wire_mapping.py::test_an_id_names_a_slug_named_kind` | DUP | `test_entity_router::test_create_slug_only_kind_is_not_auto_minted` (also checks the file) | 304/304 (c5f) |
| `services/files/test_naming.py::test_a_slug_named_kind_is_named_by_its_id` | DUP | the same router test, and `files/test_id_written_once` | 304/304 (c5f) |
| `services/files/test_naming.py::test_a_slug_named_create_with_only_a_title_takes_its_id_from_it` | DUP | the same scenario (a signal created by its title alone) | 304/304 (c5f) |

### c6 value outside an enum refused

Kept tests: `core/test_field_types.py` (pure), `services/test_enforced_enums.py`,
`routers/test_query_typed_order.py::test_a_value_outside_the_enum_is_refused_with_the_enum` (the `find`
filter, another verb), and the scenarios "A status outside the kind's list is refused with the values it
allows" (decision) and "A confidence outside low, medium and high…" (claim, `invalid_value`).

| test | verdict | covered by | mutation |
|---|---|---|---|
| `services/test_field_type_validation.py::test_enum_violation_is_refused` | MERGE | `test_enforced_enums::test_a_status_outside_the_enum_is_refused` (same function and check). Its unique assertion, `severity == "block"`, was folded in. | 201/201 |
| `services/test_enforced_enums.py::test_another_field_outside_its_enum_is_an_invalid_value` | DUP | scenario: claim confidence gives `invalid_value` | 201/201 |
| `test_v2_kinds.py::test_a_claim_status_outside_its_enum_is_refused` | DUP | decision-status scenario (`invalid_status` with `allowed`) | 201/201 |
| `routers/test_write_values_fit.py::test_a_wrong_enum_value_lists_the_allowed_values` | DUP | the same scenario (lists `allowed`) | 201/201 |

### c7 graph query by parent, backlinks and contains (router/store pairs)

Kept tests: the store tests in `services/test_graph_store.py` (in-memory, exact sets), the scenario
"Everything under a project, or only what sits directly under it" (find `parent`, transitive and not),
and "The agent reads the decision, then lists the evidence…" (backlinks).

| test | verdict | covered by | mutation |
|---|---|---|---|
| `routers/test_graph_router.py::test_contains_lists_nested_adrs` | DUP | `test_graph_store` contains tests, `test_a_padded_id_reads_the_same_node_as_its_bare_form` | 463/463 |
| `routers/test_graph_router.py::test_query_by_parent_folds_contains` | DUP | its store twin of the same name, and the scenario | 463/463 |
| `routers/test_graph_router.py::test_query_by_backlinks_of_folds_backlinks` | DUP | its store twin of the same name, and the backlinks scenario | 463/463 |
| `routers/test_graph_router.py::test_contains_default_transitive_reaches_nested_children` | DUP | store `test_contains_transitive_by_default_rolls_up_through_a_stage` | 463/463 |
| `routers/test_graph_router.py::test_contains_one_level_mode_returns_only_direct_children` | DUP | its store twin of the same name, and `test_second_register_under_same_project…` | 463/463 |
| `routers/test_graph_router.py::test_query_parent_default_transitive_reaches_nested_register_item` | DUP | the scenario (`register_item/5` under the project) | 463/463 |
| `services/test_graph_store.py::test_contains_transitive_reaches_three_level_register_item` | DUP | `test_contains_transitive_by_default_rolls_up_through_a_stage` (asserts the full set, item included) | 463/463 |

### c8 folder id wins over the frontmatter id

| test | verdict | covered by | mutation |
|---|---|---|---|
| `services/test_id_authority.py::test_folder_id_wins_over_disagreeing_frontmatter_id` | DUP | `services/files/test_identity.py::test_the_folder_wins_over_a_disagreeing_frontmatter_id` (pure, the one function `index_vault` calls) | 168/168 |

### w2 unit tests twinned by an `entities` scenario

| test | verdict | covered by | mutation |
|---|---|---|---|
| `routers/test_reparent_by_update.py::test_reparenting_keeps_the_ref_and_the_links` | DUP | "A moved option keeps its ref and the decision that chose it" | 623/623 (w2f) |
| `routers/test_reparent_by_update.py::test_reparenting_a_leaf_leaves_its_siblings_where_they_are` | DUP | "Moving one artifact leaves its siblings where they were" (`@bug:a2kay-a08`) | 623/623 (w2f) |
| `test_v2_kinds.py::test_a_refuted_claim_names_what_refuted_it` | DUP | "Refuted without counter-evidence is refused" and "Refuted together with its counter-evidence is accepted" | 623/623 (w2f) |
| `test_v2_kinds.py::test_claim_evidence_must_be_a_document_or_signal` | DUP | "Evidence of a kind that cannot back a claim is refused with the kinds that can" | 623/623 (w2f) |
| `test_v2_kinds.py::test_a_claim_with_evidence_starts_open` | DUP | "The agent states a claim, then marks it supported by a signal" | 623/623 (w2f) |
| `test_capture_kind.py::test_a_dictated_idea_waits_in_the_inbox` | DUP | "A captured idea lands in the inbox as new" | 623/623 (w2f) |
| `test_capture_kind.py::test_absorbed_without_a_target_is_refused` | DUP | "Absorbed without what it became is refused and the capture stays in the inbox" | 623/623 (w2f) |
| `routers/test_register_journal_stage.py::test_journal_duplicate_date_rejected` | DUP | "A different entry for a date that has one is refused and the first is kept" | 623/623 (w2f) |
| `routers/test_update_edits_body.py::test_one_edit_changes_one_passage` | DUP | "The agent reads the part it needs and edits only that text" | 623/623 (w2f) |
| `routers/test_update_edits_body.py::test_a_body_sent_back_after_a_cut_read_is_refused` | DUP | "A whole body sent with the version of a cut read is refused" and the stripped-marker `@bug:a2kay-p0h0.84` scenario | 623/623 (w2f) |

Limit: the claim, capture and journal rules are pack YAML (`requires`, `evidence` targets), which
mutmut does not mutate. The scenarios exercise the same YAML on the same verbs, so removing a rule fails
the scenario.

## Kept: candidates that mutation showed are unique

| test | mutants only it kills | what it catches |
|---|---|---|
| `routers/test_query_typed_order.py::test_an_unknown_type_is_refused_with_the_registered_set` | `query_filter.QueryShape.__init__` #20, #21 (`n in inline or n not in schemas` flipped) | `find(type=<unknown>)` silently answering instead of refusing. No scenario calls `find` with an unknown type. |
| `test_wire_v2_scenarios.py::test_a_name_several_entities_answer_to_is_ambiguous` | `addressing.resolve` #22, #24, #27, `resolve_existing` #5 (`text`/`argument` dropped from `ambiguous_ref`) | the refusal naming *which argument* and *what text* was ambiguous. The read scenario checks only the candidates. |
| `services/files/test_naming.py::test_a_slug_named_create_with_nothing_to_name_it_by_is_refused` | `files/store.VaultEntityStore.create` #10 (a `None` title becomes the id `"none"`), #24, #25, #27 (the `id_required` message lost) | a create with no title at all, and the refusal's message. The catalogue test sends `title=" "` and checks details only. |
| `routers/test_register_journal_stage.py::test_journal_entry_created_for_a_date` | `files/placement.EntityPlacement.build_args` #35, #37, #41, #43, #45, #49 (`yyyy`/`mm` taken from the wrong group, or `None`) | the `journal/YYYY/MM/` path. The journal scenarios never look at the path. |

mutmut reported these lost mutants as "segfault" in its batch run. Run one at a time under the kept
selection, each mutant passed, so each is a real survivor.

## Not attempted in this pass, left in place

- `test_entity_store.py` stale-version tests: they are the only check of the memory adapter's own
  conflict code (two backends behind one surface, AGENTS.md §2).
- `core/test_version.py`, `sensitivity/test_surfaces.py`, `jobs/test_spoke_client.py`: pure logic, a
  restricted-content boundary, and a process boundary.
- Per-verb unknown-type checks on verbs no scenario takes the input on (create was proven above; the
  others were not candidates).
- Placement drift: the merged tests stay in their existing files (`test_enforced_enums.py`, the
  catalogue). The AGENTS.md table would put them in `tests/services/test_validation.py` and
  `tests/routers/test_entity.py`. Renaming files is a separate pass.

# Second pass: the `index` domain

openspec `use-case-layer` §3b, second pass. Planned order was index, surface, attachments, history, jobs,
owner. Only `index` was finished; the run was stopped there to switch to a faster method (see "Cost").
Candidate deletions drafted for the other five domains were reverted unproven, so their tests are as at
`HEAD`. Tests over modules moving to the shelf (file kind, jsonl logs, process locks, partial time, token
gate, verb CLI, and batch 4: `owner/clients.py`, `services/jobs/trust.py`, `transport/version.py`,
`menubar/worker.py`, `core/off_loop.py`) were not touched.

## Totals

| | collected items | test time of the touched files, serial |
|---|---|---|
| i0 find matrix (`test_result_invariants.py`) | 738 → 38 (**−700**) | 17.2 s → 5.7 s |
| ix index candidates (13 files) | 164 → 113 (**−51**) | 27.3 s → 19.7 s (the deleted tests' own time: 9.7 s) |
| **removed** | **751** | **~21 s** |

## Method

The first pass's method (mutmut 3.8 in a throwaway copy, `mutate_only_covered_lines`, generate on what the
candidates cover, kill set **K**), with two changes:

- *After-state overlay.* The kept run copies the worktree's edited and deleted test files into the sandbox, so
  it runs the suite as it will be, not the old suite with candidates `--deselect`ed.
- *Re-check of every lost mutant.* mutmut marked 113 lost mutants "suspicious" (the first pass's "segfault").
  Each lost mutant was re-run alone (`MUTANT_UNDER_TEST`) against the after-state kept selection; then the
  real survivors were run against every candidate to name the test that kills them, and that test was put back.

Kept selection: 37 unit files over find, read, the graph and search (`test_graph_router`, `test_query_typed_order`,
`test_read_size`, `test_entity_router`, `test_wire_v2_scenarios`, `test_links_as_values`, `services/search/`,
`test_graph_store*`, `test_graph_indexer`, `sensitivity/`, `contracts/test_questions`, `contracts/test_privacy`, …)
and the `index`, `entities` and `surface` scenarios, `-m "not git and not subprocess and not net and not model and
not slow and not macos"`. Deselected in every kept run: `contracts/test_mcp_names_resolve.py::test_every_named_identifier_resolves`
(it scans `src/` for `hint=` strings and fails on mutmut's rewritten source) and
`services/test_history_services.py::test_the_sweep_service_runs_on_first_start_and_then_waits_a_day` (it failed
mutmut's clean run under load once and passed alone).

| cluster | mutated modules | mutants | K | K killed by kept, after deleting |
|---|---|---|---|---|
| i0 find matrix | `routers/graph.py`, `retrieval.py`, `query_filter.py`, `core/cursor.py`, `graph_store.py`, `search/index.py`, `search/query.py`, `core/sensitivity.py` | 3228 | 1888 | 1869 by the 20 rows alone; all 1888 with the kept selection |
| ix index | the above (no `sensitivity`) plus `routers/search.py`, `routers/entity.py`, `entity_view.py`, `core/sections.py`, `addressing.py`, `link_resolution.py`, `graph_indexer.py` | 5272 | 3119 | 3043, then 3119 with 8 tests put back (below) |

## i0: the find matrix, merged into a pairwise cover

`test_every_find_page_keeps_its_invariants` was the full product of six axes: text (name, text, related, mixed,
none) × filter (none, type, parent) × order (none, title) × facet (none, column, wide, list) × principal (cli,
mcp) × limit (1, 3, 20) = 720 items, each a full cursor walk checked by `walk_pages`. It is now `PAIRWISE`, 20
rows in which every pair of axis values meets at least once. Verdict: MERGE. Mutation: the 20 rows alone
kill 1869 of the 1888 mutants the 720 kill; the other 19 (`GraphRouter.__init__`, `Retrieval.__init__`,
`_Filter.compile`, `GraphStore.open`/`query_page`/`facet`/`match_uris`, `SearchStore.__init__`/`open`) are each
killed by the kept selection. No axis was dropped: each value still appears with every value of every other axis.

## ix: deleted, per test

DUP: a scenario or a kept test asserts the same behaviour. Mutation for every row: the K mutants the candidates
killed are all killed by the kept selection plus the tests in "Kept".

| test | covered by |
|---|---|
| `test_r3_find_contract.py::test_where_null_means_missing_and_not_null_means_present` | "A field left empty is found with null, a filled one with not null" |
| `test_r3_find_contract.py::test_a_negative_limit_is_refused` | "A negative limit is refused" (also asserts `details.argument`) |
| `test_r3_find_contract.py::test_numeric_ids_list_in_number_order` | "Ids are listed in number order" |
| `services/search/test_find_alias.py::test_a_row_found_by_alias_names_the_alias` | "The agent finds the alias holder and reads it by its ref" (`items.0.alias`) |
| `services/search/test_find_alias.py::test_a_row_found_by_title_or_ref_names_no_alias` | the alias scenarios and the kept prefix test |
| `routers/test_query_typed_order.py::test_a_cursor_replayed_against_another_query_is_refused` | "A cursor resumes only the query that returned it" |
| `routers/test_query_typed_order.py::test_an_unknown_order_field_is_refused` | "An unknown filter field or order key is refused with the ones that exist" |
| `routers/test_query_typed_order.py::test_a_field_the_kind_does_not_have_is_refused` | the same scenario (`invalid_filter`, suggests `status`) |
| `routers/test_query_typed_order.py::test_total_counts_every_match_not_the_page` | "A parent's read counts its children…" (`limit: 0`, `total` 23), the find matrix |
| `routers/test_query_typed_order.py::test_total_holds_under_a_transitive_parent` | the same scenario, "Everything under a project…" |
| `routers/test_graph_router.py::test_walk_returns_neighbors` | "The agent reads the decision, then lists the evidence…" |
| `routers/test_graph_router.py::test_query_by_kind_folds_list` | the find matrix (type filter), every `find {"type": …}` scenario |
| `routers/test_graph_router.py::test_query_by_outgoing_of_folds_outgoing` | "The agent reads the decision, then lists the evidence…" (`outgoing_of`, total 22) |
| `routers/test_graph_router.py::test_query_where_filters_by_title` | the `where` scenarios and the kept `test_where_takes_an_operator_map` |
| `routers/test_graph_router.py::test_query_unknown_where_field_is_refused` | "An unknown filter field or order key is refused…" |
| `routers/test_graph_router.py::test_query_paginates` | "Paging to the end misses nothing…", the find matrix |
| `routers/test_graph_router.py::test_query_parent_one_level_opt_out_misses_nested_register_item` | "Everything under a project, or only what sits directly under it" |
| `routers/test_graph_router.py::test_second_register_under_same_project_is_not_blocked_by_transitive_rollup` | the same scenario |
| `routers/test_graph_router.py::test_a_padded_id_reads_the_same_node_as_its_bare_form` | "A padded id walks the same links as the plain one" (`@bug:a2kay-wj2`) |
| `core/test_cursor.py::test_graph_query_rejects_a_malformed_cursor` | `test_a_malformed_cursor_is_an_input_error` (pure, kept) |
| `core/test_cursor.py::test_graph_query_pages_are_stable_across_an_interleaved_write` | kept `test_paging_to_the_end_yields_every_row_once` (kills the same two `decode_bound` mutants), `test_result_invariants` paging-across-a-write tests |
| `services/search/test_search_matches.py::test_a_quoted_phrase_matches_as_a_phrase` | "A word finds its forms, a quoted phrase finds only itself" |
| `services/search/test_search_matches.py::test_every_word_must_occur_somewhere_in_the_entity` | the same scenario, "A word no entity holds finds nothing" |
| `services/search/test_search_matches.py::test_one_hit_per_entity_with_its_passage_count` | the find matrix (`walk_pages`: no entity twice) |
| `routers/test_wire_v2_scenarios.py::test_an_alias_one_entity_answers_to_is_that_entity` | "The code itself opens the entity that answers to it" |
| `routers/test_wire_v2_scenarios.py::test_a_name_nothing_answers_to_points_at_find` | "A misspelled name is refused with a pointer to find" |
| `routers/test_wire_v2_scenarios.py::test_a_cursor_is_bound_to_its_query_text_and_facet_included` | "A cursor resumes only the query that returned it" |
| `routers/test_padded_id_identity.py` (whole file, 4) | "A padded id reads the same entity", "A padded id walks the same links…", and the create paths in `entities` |
| `routers/test_read_size.py::test_children_are_counted_not_listed` | "A parent's read counts its children instead of listing them" |
| `routers/test_read_size.py::test_backlinks_are_capped_at_twenty_and_counted_by_type_and_edge` | "The agent reads the decision…" (20 links, `link_counts` 22) |
| `routers/test_read_size.py::test_a_child_names_its_parent_in_ancestors_not_as_a_link` | "Everything under a project…" (`ancestors.*.ref`) |
| `routers/test_read_size.py::test_short_body_comes_back_whole_without_an_outline` | "The agent follows a find hit into the section it came from" |
| `routers/test_read_size.py::test_long_body_is_lead_plus_outline` | "A transcript on one long line is read part by part" |
| `routers/test_read_size.py::test_section_returns_that_section` | "The agent follows a find hit into the section…" (contains / does not contain) |
| `routers/test_read_size.py::test_star_returns_the_whole_body` | the part-by-part scenario (`every part … reads back the whole body`) |
| `routers/test_read_size.py::test_every_part_of_a_long_body_is_reachable_and_every_read_fits` (2 items) | the same scenario |
| `routers/test_entity_router.py::test_read_returns_version_and_counts_children` | "A parent's read counts its children…" |
| `routers/test_entity_router.py::test_read_lists_each_linked_entity_once` | "The agent reads the decision…" and "A claim's read shows the decision that rests on it" |
| `routers/test_entity_router.py::test_read_missing_is_not_found` | "A misspelled name is refused with a pointer to find" |
| `services/test_entity_reader.py::test_missing_id_raises_not_found` | the same scenario, `test_mcp_resources::test_missing_id_resource_raises` |
| `test_self_correcting_errors.py::test_read_registered_type_missing_entity_raises_not_found` | the same |
| `services/test_resolve_kind_id.py::test_kind_id_anchor_binds_unambiguously`, `test_bare_unambiguous_id_resolves`, `test_zero_padded_bare_id_resolves_to_unpadded_node`, `test_alias_resolves_to_its_entity`, `test_zero_padded_kind_id_anchor_resolves` | the read-by-code, padded-id and alias scenarios; the other 8 tests in the file stay |

## ix: kept, because mutation showed they are unique

| test | mutants only it kills | what it catches |
|---|---|---|
| `routers/test_read_size.py::test_unknown_section_is_refused_with_the_outline_as_hint` | `core/sections.hint` #1, `entity_view._section_view` #38, #41 | the hint text of an unknown section. The scenario checks the code and the allowed ids, not the hint. |
| `routers/test_read_size.py::test_link_counts_absent_when_both_lists_are_complete` | `entity_view.link_rows` #6 | `link_counts` left out when nothing was cut |
| `routers/test_wire_v2_scenarios.py::test_facet_counts_the_whole_match_set` | `GraphStore.facet` #25, #26, `retrieval._facet` (19 mutants) | facet counts over the whole match set, not the page |
| `routers/test_wire_v2_scenarios.py::test_edge_narrows_a_link_walk` | `retrieval._edge` #9, #12–#14 and 6 more | `edge` narrowing a `backlinks_of` walk |
| `test_r3_find_contract.py::test_where_takes_an_operator_map` | `QueryShape.__init__` #55–#58 | the nested `{"date": {">=": …}}` form on a field the kind gets from the kernel (`created`) |
| `routers/test_graph_router.py::test_backlinks_filter_by_origin` | `GraphStore.bind_containment` #27, #28 | backlinks filtered by the origin's kind |
| `core/test_cursor.py::test_paging_to_the_end_yields_every_row_once` | `cursor.decode_bound` #8, #11 | a decoded keyset bound of the wrong type |
| `services/search/test_find_alias.py::test_a_prefix_of_an_alias_names_the_alias` | `SearchStore.matches` #38 (a timeout) | a prefix of an alias naming that alias |

## Cost

| phase | wall time |
|---|---|
| setup: sandbox resync, `uv sync`, scripts | ~30 min |
| i0 generate (3228 mutants; a surviving mutant re-runs all 720 matrix items) | 22 min |
| i0 kept (20 rows only) | 4 min |
| ix generate (5272 mutants, 52 candidates alone) | 29 min |
| ix kept, attempts 1–3 (broad kept: `xdist_group` marker unknown under `-p no:xdist`; `test_mcp_names_resolve` fails on mutated source; disk full from 22,000 left-over pytest temp dirs) | ~100 min, no result |
| ix kept, attempt 4 (narrow kept, 1788 left-over mutants; a flaky clean run) | 43 min, no result |
| ix kept, attempt 5 | ~45 min |
| re-check of 120 lost mutants, one by one, plus finding the killers | ~60 min |

The kept run's mutants ran **185 tests each on average** (median 158, max 542): mutmut picks every test that
calls the mutated function, and every router function is called by most of the suite. The serial stats run
and the serial clean run of the kept selection (17–24 min each) came before any mutant ran, on every attempt.

Limit: subprocess-driven scenarios (`@subprocess`) run unmutated code in the child, so mutation cannot credit
them. This mattered for the `jobs` and `owner` domains, not for `index`.
