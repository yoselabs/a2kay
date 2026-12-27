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
| c5 slug-named kind | `files/store.py`, `files/placement.py`, `core/vault/slug.py`, `routers/entity.py` | 473 | 304 | 300, then 304 with 1 kept (c5f) |
| c6 enum | `validation.py`, `core/schema/field_types.py` | 409 | 201 | 201 |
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
| `routers/writes/test_update_sets.py::test_a_stale_update_is_refused_with_the_current_entity` | DUP | keeper [update] | 220/220 |
| `routers/writes/test_update_sets.py::test_force_skips_the_comparison` | DUP | scenario "A forced write overwrites…" | 220/220 |
| `routers/writes/test_reparent_by_update.py::test_a_stale_version_on_a_parent_only_update_is_a_conflict` | DUP | keeper [reparent] (its file-unchanged check covers the move) | 220/220 |
| `routers/entity/test_entity_router.py::test_update_with_stale_if_version_conflicts` | DUP | keeper [update] | 220/220 |
| `routers/entity/test_entity_router.py::test_update_with_matching_if_version_succeeds` | DUP | every scenario update | 220/220 |
| `routers/writes/test_update_edits_body.py::test_a_stale_version_is_a_conflict_before_any_edit` | DUP | keeper. The conflict-before-edit ordering left no mutant only it kills. | 220/220 |
| `routers/discovery/test_ui_needs.py::test_a_conflict_carries_the_read_model` | DUP | `test_entity_wire_mapping…in_the_reads_shape` (same equality assertion) | 220/220 |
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
| `routers/discovery/test_meta_router.py::test_an_unknown_kind_is_refused` | DUP | scenario intro `{"kind": "starship"}`. The registered set comes from `require_type`. | 89/89 (c3f) |
| `test_mcp_resources.py::test_browse_unknown_type_raises` | DUP | scenario resource `kay://entity/starship` | 89/89 (c3f) |
| `services/entity/test_entity_reader.py::test_unknown_type_raises_unknown_type` | DUP | `test_mcp_resources…test_unknown_type_resource_raises` (same function, one level up) | 89/89 (c3f) |
| `test_self_correcting_errors.py::test_ontology_store_get_unknown_type_lists_registered` | DUP | `require_type` test (`get` delegates) | 89/89 (c3f) |
| `test_self_correcting_errors.py::test_create_unregistered_type_raises_unknown_type` | DUP | `require_type` test, and every create through `_entity_helpers`/`store` | 12/12 (c3b, the call sites) |

### c4 ambiguous name refused with candidates

Kept tests: `routers/writes/test_links_as_values.py` (update of a link field, ambiguous mention),
`test_wire_v2_scenarios.py::test_a_name_several_entities_answer_to_is_ambiguous`, and the scenario
"A name two entities answer to is refused with both of them" (read).

| test | verdict | covered by | mutation |
|---|---|---|---|
| `routers/writes/test_write_values_fit.py::test_an_ambiguous_name_is_refused_with_candidates` | DUP | `test_links_as_values` update of an ambiguous link field (same router path, candidates asserted) | 500/500 (c4f) |
| `routers/writes/test_links_as_values.py::test_an_ambiguous_create_writes_nothing` | DUP | the same resolution path. Nothing-written is also asserted on update. | 500/500 (c4f) |
| `services/graph/test_graph_store.py::test_resolve_returns_candidates_when_ambiguous` | DUP | read scenario and router tests over the same `resolve` | 500/500 (c4f) |

### c5 slug-named kind: id from the title

| test | verdict | covered by | mutation |
|---|---|---|---|
| `routers/entity/test_entity_router.py::test_a_slug_named_create_with_only_a_title_takes_its_id_from_the_title` | DUP | scenario "A deleted name is never given to a new entity" (`@bug:a2kay-p0h0.86`): a signal, a slug-named kind, created by its title alone | 304/304 (c5f) |
| `routers/entity/test_entity_router.py::test_a_slug_named_create_with_nothing_to_name_it_by_is_refused` | DUP | `test_error_catalogue_scenarios::test_a_slug_named_create_with_nothing_to_name_it_by` (identical input, asserts details) plus the kept store test (asserts the message) | 304/304 (c5f) |
| `routers/entity/test_entity_wire_mapping.py::test_an_id_names_a_slug_named_kind` | DUP | `test_entity_router::test_create_slug_only_kind_is_not_auto_minted` (also checks the file) | 304/304 (c5f) |
| `services/files/test_naming.py::test_a_slug_named_kind_is_named_by_its_id` | DUP | the same router test, and `files/test_id_written_once` | 304/304 (c5f) |
| `services/files/test_naming.py::test_a_slug_named_create_with_only_a_title_takes_its_id_from_it` | DUP | the same scenario (a signal created by its title alone) | 304/304 (c5f) |

### c6 value outside an enum refused

Kept tests: `core/schema/test_field_types.py` (pure), `services/validation/test_enforced_enums.py`,
`routers/discovery/test_query_typed_order.py::test_a_value_outside_the_enum_is_refused_with_the_enum` (the `find`
filter, another verb), and the scenarios "A status outside the kind's list is refused with the values it
allows" (decision) and "A confidence outside low, medium and high…" (claim, `invalid_value`).

| test | verdict | covered by | mutation |
|---|---|---|---|
| `services/entity/test_field_type_validation.py::test_enum_violation_is_refused` | MERGE | `test_enforced_enums::test_a_status_outside_the_enum_is_refused` (same function and check). Its unique assertion, `severity == "block"`, was folded in. | 201/201 |
| `services/validation/test_enforced_enums.py::test_another_field_outside_its_enum_is_an_invalid_value` | DUP | scenario: claim confidence gives `invalid_value` | 201/201 |
| `test_v2_kinds.py::test_a_claim_status_outside_its_enum_is_refused` | DUP | decision-status scenario (`invalid_status` with `allowed`) | 201/201 |
| `routers/writes/test_write_values_fit.py::test_a_wrong_enum_value_lists_the_allowed_values` | DUP | the same scenario (lists `allowed`) | 201/201 |

### c7 graph query by parent, backlinks and contains (router/store pairs)

Kept tests: the store tests in `services/graph/test_graph_store.py` (in-memory, exact sets), the scenario
"Everything under a project, or only what sits directly under it" (find `parent`, transitive and not),
and "The agent reads the decision, then lists the evidence…" (backlinks).

| test | verdict | covered by | mutation |
|---|---|---|---|
| `routers/discovery/test_graph_router.py::test_contains_lists_nested_adrs` | DUP | `test_graph_store` contains tests, `test_a_padded_id_reads_the_same_node_as_its_bare_form` | 463/463 |
| `routers/discovery/test_graph_router.py::test_query_by_parent_folds_contains` | DUP | its store twin of the same name, and the scenario | 463/463 |
| `routers/discovery/test_graph_router.py::test_query_by_backlinks_of_folds_backlinks` | DUP | its store twin of the same name, and the backlinks scenario | 463/463 |
| `routers/discovery/test_graph_router.py::test_contains_default_transitive_reaches_nested_children` | DUP | store `test_contains_transitive_by_default_rolls_up_through_a_stage` | 463/463 |
| `routers/discovery/test_graph_router.py::test_contains_one_level_mode_returns_only_direct_children` | DUP | its store twin of the same name, and `test_second_register_under_same_project…` | 463/463 |
| `routers/discovery/test_graph_router.py::test_query_parent_default_transitive_reaches_nested_register_item` | DUP | the scenario (`register_item/5` under the project) | 463/463 |
| `services/graph/test_graph_store.py::test_contains_transitive_reaches_three_level_register_item` | DUP | `test_contains_transitive_by_default_rolls_up_through_a_stage` (asserts the full set, item included) | 463/463 |

### c8 folder id wins over the frontmatter id

| test | verdict | covered by | mutation |
|---|---|---|---|
| `services/entity/test_id_authority.py::test_folder_id_wins_over_disagreeing_frontmatter_id` | DUP | `services/files/test_identity.py::test_the_folder_wins_over_a_disagreeing_frontmatter_id` (pure, the one function `index_vault` calls) | 168/168 |

### w2 unit tests twinned by an `entities` scenario

| test | verdict | covered by | mutation |
|---|---|---|---|
| `routers/writes/test_reparent_by_update.py::test_reparenting_keeps_the_ref_and_the_links` | DUP | "A moved option keeps its ref and the decision that chose it" | 623/623 (w2f) |
| `routers/writes/test_reparent_by_update.py::test_reparenting_a_leaf_leaves_its_siblings_where_they_are` | DUP | "Moving one artifact leaves its siblings where they were" (`@bug:a2kay-a08`) | 623/623 (w2f) |
| `test_v2_kinds.py::test_a_refuted_claim_names_what_refuted_it` | DUP | "Refuted without counter-evidence is refused" and "Refuted together with its counter-evidence is accepted" | 623/623 (w2f) |
| `test_v2_kinds.py::test_claim_evidence_must_be_a_document_or_signal` | DUP | "Evidence of a kind that cannot back a claim is refused with the kinds that can" | 623/623 (w2f) |
| `test_v2_kinds.py::test_a_claim_with_evidence_starts_open` | DUP | "The agent states a claim, then marks it supported by a signal" | 623/623 (w2f) |
| `test_capture_kind.py::test_a_dictated_idea_waits_in_the_inbox` | DUP | "A captured idea lands in the inbox as new" | 623/623 (w2f) |
| `test_capture_kind.py::test_absorbed_without_a_target_is_refused` | DUP | "Absorbed without what it became is refused and the capture stays in the inbox" | 623/623 (w2f) |
| `routers/test_register_journal_stage.py::test_journal_duplicate_date_rejected` | DUP | "A different entry for a date that has one is refused and the first is kept" | 623/623 (w2f) |
| `routers/writes/test_update_edits_body.py::test_one_edit_changes_one_passage` | DUP | "The agent reads the part it needs and edits only that text" | 623/623 (w2f) |
| `routers/writes/test_update_edits_body.py::test_a_body_sent_back_after_a_cut_read_is_refused` | DUP | "A whole body sent with the version of a cut read is refused" and the stripped-marker `@bug:a2kay-p0h0.84` scenario | 623/623 (w2f) |

Limit: the claim, capture and journal rules are pack YAML (`requires`, `evidence` targets), which
mutmut does not mutate. The scenarios exercise the same YAML on the same verbs, so removing a rule fails
the scenario.

## Kept: candidates that mutation showed are unique

| test | mutants only it kills | what it catches |
|---|---|---|
| `routers/discovery/test_query_typed_order.py::test_an_unknown_type_is_refused_with_the_registered_set` | `query_filter.QueryShape.__init__` #20, #21 (`n in inline or n not in schemas` flipped) | `find(type=<unknown>)` silently answering instead of refusing. No scenario calls `find` with an unknown type. |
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
  catalogue). The AGENTS.md table would put them in `tests/services/validation/test_validation.py` and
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
`services/history/test_history_services.py::test_the_sweep_service_runs_on_first_start_and_then_waits_a_day` (it failed
mutmut's clean run under load once and passed alone).

| cluster | mutated modules | mutants | K | K killed by kept, after deleting |
|---|---|---|---|---|
| i0 find matrix | `routers/graph.py`, `retrieval.py`, `query_filter.py`, `core/cursor.py`, `graph_store.py`, `search/index.py`, `search/query.py`, `core/sensitivity.py` | 3228 | 1888 | 1869 by the 20 rows alone; all 1888 with the kept selection |
| ix index | the above (no `sensitivity`) plus `routers/search.py`, `routers/entity.py`, `entity_view.py`, `core/vault/sections.py`, `addressing.py`, `link_resolution.py`, `graph_indexer.py` | 5272 | 3119 | 3043, then 3119 with 8 tests put back (below) |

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
| `routers/discovery/test_query_typed_order.py::test_a_cursor_replayed_against_another_query_is_refused` | "A cursor resumes only the query that returned it" |
| `routers/discovery/test_query_typed_order.py::test_an_unknown_order_field_is_refused` | "An unknown filter field or order key is refused with the ones that exist" |
| `routers/discovery/test_query_typed_order.py::test_a_field_the_kind_does_not_have_is_refused` | the same scenario (`invalid_filter`, suggests `status`) |
| `routers/discovery/test_query_typed_order.py::test_total_counts_every_match_not_the_page` | "A parent's read counts its children…" (`limit: 0`, `total` 23), the find matrix |
| `routers/discovery/test_query_typed_order.py::test_total_holds_under_a_transitive_parent` | the same scenario, "Everything under a project…" |
| `routers/discovery/test_graph_router.py::test_walk_returns_neighbors` | "The agent reads the decision, then lists the evidence…" |
| `routers/discovery/test_graph_router.py::test_query_by_kind_folds_list` | the find matrix (type filter), every `find {"type": …}` scenario |
| `routers/discovery/test_graph_router.py::test_query_by_outgoing_of_folds_outgoing` | "The agent reads the decision, then lists the evidence…" (`outgoing_of`, total 22) |
| `routers/discovery/test_graph_router.py::test_query_where_filters_by_title` | the `where` scenarios and the kept `test_where_takes_an_operator_map` |
| `routers/discovery/test_graph_router.py::test_query_unknown_where_field_is_refused` | "An unknown filter field or order key is refused…" |
| `routers/discovery/test_graph_router.py::test_query_paginates` | "Paging to the end misses nothing…", the find matrix |
| `routers/discovery/test_graph_router.py::test_query_parent_one_level_opt_out_misses_nested_register_item` | "Everything under a project, or only what sits directly under it" |
| `routers/discovery/test_graph_router.py::test_second_register_under_same_project_is_not_blocked_by_transitive_rollup` | the same scenario |
| `routers/discovery/test_graph_router.py::test_a_padded_id_reads_the_same_node_as_its_bare_form` | "A padded id walks the same links as the plain one" (`@bug:a2kay-wj2`) |
| `core/test_cursor.py::test_graph_query_rejects_a_malformed_cursor` | `test_a_malformed_cursor_is_an_input_error` (pure, kept) |
| `core/test_cursor.py::test_graph_query_pages_are_stable_across_an_interleaved_write` | kept `test_paging_to_the_end_yields_every_row_once` (kills the same two `decode_bound` mutants), `test_result_invariants` paging-across-a-write tests |
| `services/search/test_search_matches.py::test_a_quoted_phrase_matches_as_a_phrase` | "A word finds its forms, a quoted phrase finds only itself" |
| `services/search/test_search_matches.py::test_every_word_must_occur_somewhere_in_the_entity` | the same scenario, "A word no entity holds finds nothing" |
| `services/search/test_search_matches.py::test_one_hit_per_entity_with_its_passage_count` | the find matrix (`walk_pages`: no entity twice) |
| `routers/test_wire_v2_scenarios.py::test_an_alias_one_entity_answers_to_is_that_entity` | "The code itself opens the entity that answers to it" |
| `routers/test_wire_v2_scenarios.py::test_a_name_nothing_answers_to_points_at_find` | "A misspelled name is refused with a pointer to find" |
| `routers/test_wire_v2_scenarios.py::test_a_cursor_is_bound_to_its_query_text_and_facet_included` | "A cursor resumes only the query that returned it" |
| `routers/test_padded_id_identity.py` (whole file, 4) | "A padded id reads the same entity", "A padded id walks the same links…", and the create paths in `entities` |
| `routers/entity/test_read_size.py::test_children_are_counted_not_listed` | "A parent's read counts its children instead of listing them" |
| `routers/entity/test_read_size.py::test_backlinks_are_capped_at_twenty_and_counted_by_type_and_edge` | "The agent reads the decision…" (20 links, `link_counts` 22) |
| `routers/entity/test_read_size.py::test_a_child_names_its_parent_in_ancestors_not_as_a_link` | "Everything under a project…" (`ancestors.*.ref`) |
| `routers/entity/test_read_size.py::test_short_body_comes_back_whole_without_an_outline` | "The agent follows a find hit into the section it came from" |
| `routers/entity/test_read_size.py::test_long_body_is_lead_plus_outline` | "A transcript on one long line is read part by part" |
| `routers/entity/test_read_size.py::test_section_returns_that_section` | "The agent follows a find hit into the section…" (contains / does not contain) |
| `routers/entity/test_read_size.py::test_star_returns_the_whole_body` | the part-by-part scenario (`every part … reads back the whole body`) |
| `routers/entity/test_read_size.py::test_every_part_of_a_long_body_is_reachable_and_every_read_fits` (2 items) | the same scenario |
| `routers/entity/test_entity_router.py::test_read_returns_version_and_counts_children` | "A parent's read counts its children…" |
| `routers/entity/test_entity_router.py::test_read_lists_each_linked_entity_once` | "The agent reads the decision…" and "A claim's read shows the decision that rests on it" |
| `routers/entity/test_entity_router.py::test_read_missing_is_not_found` | "A misspelled name is refused with a pointer to find" |
| `services/entity/test_entity_reader.py::test_missing_id_raises_not_found` | the same scenario, `test_mcp_resources::test_missing_id_resource_raises` |
| `test_self_correcting_errors.py::test_read_registered_type_missing_entity_raises_not_found` | the same |
| `services/ontology/test_resolve_kind_id.py::test_kind_id_anchor_binds_unambiguously`, `test_bare_unambiguous_id_resolves`, `test_zero_padded_bare_id_resolves_to_unpadded_node`, `test_alias_resolves_to_its_entity`, `test_zero_padded_kind_id_anchor_resolves` | the read-by-code, padded-id and alias scenarios; the other 8 tests in the file stay |

## ix: kept, because mutation showed they are unique

| test | mutants only it kills | what it catches |
|---|---|---|
| `routers/entity/test_read_size.py::test_unknown_section_is_refused_with_the_outline_as_hint` | `core/vault/sections.hint` #1, `entity_view._section_view` #38, #41 | the hint text of an unknown section. The scenario checks the code and the allowed ids, not the hint. |
| `routers/entity/test_read_size.py::test_link_counts_absent_when_both_lists_are_complete` | `entity_view.link_rows` #6 | `link_counts` left out when nothing was cut |
| `routers/test_wire_v2_scenarios.py::test_facet_counts_the_whole_match_set` | `GraphStore.facet` #25, #26, `retrieval._facet` (19 mutants) | facet counts over the whole match set, not the page |
| `routers/test_wire_v2_scenarios.py::test_edge_narrows_a_link_walk` | `retrieval._edge` #9, #12–#14 and 6 more | `edge` narrowing a `backlinks_of` walk |
| `test_r3_find_contract.py::test_where_takes_an_operator_map` | `QueryShape.__init__` #55–#58 | the nested `{"date": {">=": …}}` form on a field the kind gets from the kernel (`created`) |
| `routers/discovery/test_graph_router.py::test_backlinks_filter_by_origin` | `GraphStore.bind_containment` #27, #28 | backlinks filtered by the origin's kind |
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

# Third pass: `attachments`, `surface`, `history`, `jobs`, `owner`, and table merges everywhere

openspec `use-case-layer` §3b. Owner decisions (2026-10-10): run in an OrbStack container; shrink by (A) deleting
a test only when mutation proves nothing is lost, and (B) merging tests that check one function on different
inputs into one table; no risk budget. Branch `spike/pytest-bdd`, nothing committed. The baseline is the
worktree after the `index` pass. Tests over modules moving to the shelf, `tests/conftest.py`,
`tests/usecases/conftest.py`, `tests/usecases/steps/` and `tests/owner/test_owner_login_item.py` were not touched.

## Totals

Unit suite (`tests/` without `tests/usecases/`, `tests/conftest.py` and `tests/owner/test_owner_login_item.py`, which
other work owns; items counted in the container), before = the worktree after the `index` pass:

| | test functions | test lines | pytest items |
|---|---|---|---|
| before | 2,007 | 38,050 | 2,397 |
| after | 1,794 | 36,984 | 2,309 |
| **change** | **−213** | **−1,066** | **−88** |

| step | domain | functions | lines (approx.) | items |
|---|---|---|---|---|
| A, deleted | attachments | −2 | −17 | −2 |
| A, deleted | surface | −26 | −267 | −26 |
| A, deleted | history | −31 | −355 | −31 |
| A, deleted | jobs | −18 | −304 | −18 |
| A, deleted | owner | −11 | −134 | −11 |
| A, deleted | helpers left unused, 3 files left empty | – | ~−150 | – |
| B, merged into tables | every domain (79 files touched in all) | −125 | ~+150 | 0 |

- Deleting cut 88 functions and 88 items. Merging cut 125 functions and no item: each old test is a row.
- Tables cost lines: the merge-only files went from 8,312 to 8,449 lines. The line cut is all deletion.
- The scenarios (215 items) did not change. The container suite's pytest time: 52 s before, 56 s after, which is
  run-to-run noise (other sessions shared the machine).

## Method

`just prune <domain>` (`scripts/prune/run.py`, in the image of `scripts/prune/test.Dockerfile`). It is
`test-pruning-method.md` §3.3 with the lessons of the `index` pass built in:

- **mutmut only generates.** Mutants are made on the domain's modules (`scripts/prune/domains.toml`), only on
  the lines the candidate tests cover. The script runs them itself: one fresh pytest process per mutant
  (`MUTANT_UNDER_TEST`, `PYTHONPATH` on the mutants tree, so child processes run mutated code too), its own
  temp dir removed after each run.
- **Each mutant runs only the tests whose coverage context reaches its lines** (the changed lines widened to
  their statement), not every test that reaches its function. Stage A ran 3–14 tests per mutant; stage B
  10–190, and 675 on `owner`, where most scenarios start a server.
- **Candidates.** Unit tests owned by the domain (most of their covered lines in its modules) whose lines are
  all covered by the scenarios or by other unit tests. Kept set: every other test that reaches the domain's
  modules, scenarios included. Marks left out of every run: `model`, `macos`, `net`, `slow`, `subprocess`
  (never candidates, never credited).
- **Clean run first.** The selection runs twice on the mutants tree with no mutant live; a test that fails
  there (flaky, or reading the source) is left out and, if a candidate, kept. Two were found (`history`, `owner`).
- **Verdicts.** Stage A: exit 1 is a kill with the failing tests named; a hang or a run pytest cannot finish
  (exit 2–4: a mutant that renames a parametrized test or breaks collection) is a kill credited to every
  candidate that ran. Stage B: exit 1 or a hang is detected; anything else is lost (**L**). A greedy set of
  candidates covering L is kept; then L is re-run against the kept set plus those keepers, and any mutant
  still not killed keeps every candidate that killed it.
- **Judgement on top of mutation.** A test mutation proved redundant was still kept when it is pure logic
  (§3b.4), or checks what mutmut cannot mutate: a snapshot, a schema's parameter names, verb surfaces and
  decorator arguments, docstrings, pack YAML or a question catalogue, a source scan, a security or privacy
  boundary (tokens, leases, redaction, code never executed), a process boundary, the git environment
  (identity, hooks, attributes), or a documented table (the path-shape table of `test_history.py`).

| domain | candidates | mutants | K (candidates kill) | killed by the kept set | L | keepers (functions) | deletable by mutation | deleted | after deleting |
|---|---|---|---|---|---|---|---|---|---|
| attachments | 41 | 211 | 162 | 118 | 44 | 7 | 14 | 2 | 162/162 |
| surface | 101 | 2036 | 1166 | 1039 | 127 | 34 | 44 | 26 | 1166/1166 |
| history | 135 | 1217 | 697 | 610 | 87 | 24 | 45 | 31 | 697/697 |
| jobs | 84 | 1240 | 866 | 527 | 339 | 31 | 33 | 18 | 866/866 |
| owner | 83 | 536 | 420 | 329 | 91 | 53 | 25 | 11 | 420/420 |

"After deleting": every mutant in K is killed by the kept set plus the keepers, checked by the verify run.
Mutants no test kills are not in K and were not counted before or after.

## attachments: deleted, per test

DUP for every row: mutation shows the kept set kills every mutant the test killed. "Covered by" names the
kept tests that killed most of them (the first to fail under `-x`); the last column is those mutants killed
after deleting / all of them.

| test | covered by | mutants |
|---|---|---|
| `services/files/test_projection.py::test_project_converts_html_via_seam` | `services/jobs/test_project_attachment.py::test_backstop_sweep_projects_all_pending` | 1/1 |
| `services/files/test_projection.py::test_project_unsupported_format_is_failed` | `services/jobs/test_project_attachment.py::test_backstop_sweep_projects_all_pending` | 1/1 |

## attachments: kept, because mutation showed they are unique

| kept test | mutants only it kills |
|---|---|
| `core/vault/test_attachments.py::test_a_refused_name_is_invalid_argument` | core.vault.attachments.x_safe_attachment_name #10, core.vault.attachments.x_safe_attachment_name #11, core.vault.attachments.x_safe_attachment_name #12, core.vault.attachments.x_safe_attachment_name #2 … (11) |
| `core/vault/test_attachments.py::test_an_escaping_reference_is_invalid_argument` | core.vault.attachments.x_resolve_within #10, core.vault.attachments.x_resolve_within #11, core.vault.attachments.x_resolve_within #12, core.vault.attachments.x_resolve_within #13 … (9) |
| `services/jobs/test_project_attachment.py::test_failed_conversion_marks_failed_and_keeps_entity` | bootstrap.jobs.project_attachment.x_run #51, bootstrap.jobs.project_attachment.x_run #53, bootstrap.jobs.project_attachment.x_run #54, bootstrap.jobs.project_attachment.x_run #56 … (5) |
| `services/jobs/test_project_attachment.py::test_reactive_projects_html_and_marks_done` | bootstrap.jobs.project_attachment.x_run #47, bootstrap.jobs.project_attachment.x_run #82, bootstrap.jobs.project_attachment.x_run #83, bootstrap.jobs.project_attachment.x_run #84 … (8) |
| `services/files/test_projection.py::test_high_fidelity_body_unchanged` | services.projection.x_render_stub_body #2, services.projection.x_render_stub_body #3 (2) |
| `services/files/test_projection.py::test_render_region_partial_fidelity_leads_with_callout` | services.projection.x_render_stub_body #1, services.projection.x_render_stub_body #11, services.projection.x_render_stub_body #4, services.projection.x_render_stub_body #5 … (5) |
| `services/files/test_projection.py::test_replace_region_neutralizes_embedded_sentinels` | services.projection.x__neutralize_sentinels #13, services.projection.x__neutralize_sentinels #20, services.projection.x_replace_region #10, services.projection.x_replace_region #5 (4) |


## attachments: deletable by mutation, kept on judgement

- Pure logic (§3b.4): `core/vault/test_attachments.py` (`plain_basename_is_kept`, `in_tree_reference_resolves`, `unknown_extension_is_refused`, `text_names`, `binary_names`); `services/files/test_projection.py` (`render_region_high_fidelity_has_no_callout`, `render_stub_body_prepends_callout`, the three `replace_region_*`).
- Host environment: `test_office_and_data_files_are_allowed_on_any_host` (a host with no mime database, `a2kay-6cqa`).
- Dependency drift: `test_projection_engines_installed.py::test_xlsx_projection_produces_content` (convert-md's engines; mutation of a2kay cannot see a missing engine).

## surface: deleted, per test

DUP for every row: mutation shows the kept set kills every mutant the test killed. "Covered by" names the
kept tests that killed most of them (the first to fail under `-x`); the last column is those mutants killed
after deleting / all of them.

| test | covered by | mutants |
|---|---|---|
| `core/vault/test_owner_lock.py::test_build_components_refuses_before_touching_a_derived_file` | `contracts/test_fixture_shape.py::test_every_entity_is_a_graph_node`, `routers/admin/test_admin_verify_attachments.py::test_the_cli_exits_non_zero_on_a_problem` | 130/130 |
| `core/vault/test_owner_lock.py::test_close_releases_the_lock` | `contracts/test_fixture_shape.py::test_every_entity_is_a_graph_node`, `routers/admin/test_admin_verify_attachments.py::test_the_cli_exits_non_zero_on_a_problem` | 130/130 |
| `routers/admin/test_admin_feedback_list.py::test_an_absent_since_still_means_no_filter` | `contracts/test_mcp_vocabulary.py::test_no_result_carries_a_kay_uri`, `routers/admin/test_admin_feedback_list.py::test_a_well_formed_since_filters` | 94/94 |
| `routers/discovery/test_meta_feedback.py::test_feedback_persists_one_record_and_one_audit_row` | `contracts/test_mcp_vocabulary.py::test_no_result_carries_a_kay_uri`, `contracts/test_intro_routes.py::test_every_route_runs` | 72/72 |
| `routers/discovery/test_meta_feedback.py::test_minimal_call_defaults_kind_ux_and_omits_suggestion` | `contracts/test_mcp_vocabulary.py::test_no_result_carries_a_kay_uri`, `contracts/test_intro_routes.py::test_every_route_runs` | 71/71 |
| `routers/discovery/test_meta_router.py::test_default_intro_includes_constitution_section` | `contracts/test_intro_routes.py::test_every_route_runs`, `contracts/test_mcp_vocabulary.py::test_no_result_carries_a_kay_uri` | 185/185 |
| `routers/discovery/test_meta_router.py::test_empty_vault_still_introduces_itself` | `contracts/test_intro_routes.py::test_every_route_runs`, `contracts/test_mcp_vocabulary.py::test_no_result_carries_a_kay_uri` | 195/195 |
| `services/discovery/test_discovery_service.py::test_is_stub_detects_absent_and_placeholder` | `services/discovery/test_discovery_service.py::test_user_prefers_real_distilled_overlay`, `routers/discovery/test_meta_suggest_profile.py::test_suggest_profile_degrades_without_a_kernel` | 24/24 |
| `services/test_feedback_indexing_exclusion.py::test_a_real_entity_alongside_feedback_still_indexes` | `contracts/test_mcp_vocabulary.py::test_no_result_carries_a_kay_uri`, `services/test_feedback_store.py::test_two_same_second_reports_get_distinct_filenames` | 55/55 |
| `services/test_feedback_indexing_exclusion.py::test_feedback_file_is_not_in_the_indexable_set` | `contracts/test_mcp_vocabulary.py::test_no_result_carries_a_kay_uri`, `services/test_feedback_store.py::test_two_same_second_reports_get_distinct_filenames` | 56/56 |
| `services/test_feedback_indexing_exclusion.py::test_watcher_filter_ignores_feedback_writes` | `contracts/test_mcp_vocabulary.py::test_no_result_carries_a_kay_uri`, `services/test_feedback_store.py::test_two_same_second_reports_get_distinct_filenames` | 55/55 |
| `services/test_feedback_store.py::test_empty_or_disabled_audit_still_writes_with_empty_trail` | `contracts/test_mcp_vocabulary.py::test_no_result_carries_a_kay_uri`, `routers/admin/test_admin_feedback_list.py::test_a_well_formed_since_filters` | 67/67 |
| `services/test_feedback_store.py::test_list_empty_when_no_feedback` | `contracts/test_mcp_vocabulary.py::test_no_result_carries_a_kay_uri`, `routers/admin/test_admin_feedback_list.py::test_a_well_formed_since_filters` | 2/2 |
| `services/test_feedback_store.py::test_list_filters_by_kind_most_recent_first` | `contracts/test_mcp_vocabulary.py::test_no_result_carries_a_kay_uri`, `routers/admin/test_admin_feedback_list.py::test_a_well_formed_since_filters` | 101/101 |
| `services/test_feedback_store.py::test_minimal_call_defaults_kind_ux_and_omits_suggestion` | `contracts/test_mcp_vocabulary.py::test_no_result_carries_a_kay_uri`, `services/test_feedback_store.py::test_two_same_second_reports_get_distinct_filenames` | 58/58 |
| `services/test_feedback_store.py::test_trail_carries_only_redacted_audit_fields_no_payloads` | `contracts/test_mcp_vocabulary.py::test_no_result_carries_a_kay_uri`, `services/test_feedback_store.py::test_recent_audit_window_is_embedded_as_a_trail` | 77/77 |
| `test_cli_verbs.py::test_a2kit_style_dashed_flags_are_rejected` | `contracts/test_fixture_shape.py::test_every_entity_is_a_graph_node`, `routers/admin/test_admin_history.py::test_a2kay_sync_without_a_server_syncs_itself_and_exits_non_zero_on_a_conflict` | 196/196 |
| `test_cli_verbs.py::test_list_returning_verb_renders_json` | `contracts/test_fixture_shape.py::test_every_entity_is_a_graph_node`, `routers/admin/test_admin_history.py::test_a2kay_sync_without_a_server_syncs_itself_and_exits_non_zero_on_a_conflict` | 241/241 |
| `test_cli_verbs.py::test_missing_required_flag_exits_2` | `contracts/test_fixture_shape.py::test_every_entity_is_a_graph_node`, `routers/admin/test_admin_history.py::test_a2kay_sync_without_a_server_syncs_itself_and_exits_non_zero_on_a_conflict` | 196/196 |
| `test_cli_verbs.py::test_unknown_slug_and_leaf_exit_2` | `contracts/test_fixture_shape.py::test_every_entity_is_a_graph_node`, `routers/admin/test_admin_history.py::test_a2kay_sync_without_a_server_syncs_itself_and_exits_non_zero_on_a_conflict` | 196/196 |
| `test_fastmcp_server.py::test_returns_plain_fastmcp` | `contracts/test_fixture_shape.py::test_every_entity_is_a_graph_node`, `contracts/test_mcp_names_resolve.py::test_a_stale_name_fails_the_scan` | 180/180 |
| `test_mcp_resources.py::test_browse_empty_type_lists_nothing` | `contracts/test_fixture_shape.py::test_every_entity_is_a_graph_node`, `test_mcp_resources.py::test_browse_excludes_other_types` | 159/159 |
| `test_mcp_resources.py::test_index_and_browse_reads_are_recorded` | `contracts/test_fixture_shape.py::test_every_entity_is_a_graph_node`, `test_mcp_resources.py::test_browse_excludes_other_types` | 171/171 |
| `test_owner_conflict_boot.py::test_cli_does_not_swallow_unrelated_errors` | `routers/admin/test_admin_history.py::test_a2kay_sync_with_a_server_running_asks_the_server` | 19/19 |
| `test_owner_conflict_boot.py::test_cli_refuses_a_write_on_owner_conflict` | `contracts/test_fixture_shape.py::test_every_entity_is_a_graph_node`, `routers/admin/test_admin_history.py::test_a2kay_sync_without_a_server_syncs_itself_and_exits_non_zero_on_a_conflict` | 249/249 |
| `test_server_instructions.py::test_intro_still_works_with_pitch_populated` | `contracts/test_fixture_shape.py::test_every_entity_is_a_graph_node`, `contracts/test_intro_routes.py::test_every_route_runs` | 320/320 |

## surface: kept, because mutation showed they are unique

| kept test | mutants only it kills |
|---|---|
| `contracts/test_intro_routes.py::test_a_route_asks_in_several_phrasings_and_names_what_a_row_carries` | services.discovery.x_routes #97 (1) |
| `contracts/test_intro_routes.py::test_the_map_renders_routes` | services.discovery.x_routes #61, services.discovery.x_routes #62, services.discovery.x_routes #63, services.discovery.x_routes #7 … (6) |
| `contracts/test_mcp_names_resolve.py::test_every_named_identifier_resolves` | core.uri.x_canonical_id #1, core.uri.x_canonical_id #4, core.uri.x_canonical_id #6, core.uri.x_ref #1 … (21) |
| `contracts/test_mcp_tool_list.py::test_spoke_only_arguments_are_not_shown_to_an_agent` | mcp.server.x_fastmcp_server_from_components #22 (1) |
| `routers/admin/test_admin_feedback_list.py::test_feedback_list_filters_by_kind_most_recent_first` | services.feedback_store.xǁFeedbackRecordǁfrom_frontmatter #5, services.feedback_store.xǁFeedbackRecordǁfrom_frontmatter #6, services.feedback_store.xǁFeedbackStoreǁlist #10, services.feedback_store.xǁFeedbackStoreǁlist #11 … (17) |
| `routers/discovery/test_meta_router.py::test_default_intro_returns_all_sections` | routers.meta.xǁMetaRouterǁ_manifest #38, routers.meta.xǁMetaRouterǁ_manifest #39, routers.meta.xǁMetaRouterǁ_manifest #41 (3) |
| `routers/discovery/test_ui_needs.py::test_intro_kind_returns_every_part_of_a_field` | services.discovery.x_field_definition #16, services.discovery.x_field_definition #22, services.discovery.x_field_definition #27, services.discovery.x_field_definition #33 … (8) |
| `routers/test_verb_surfaces.py::test_an_empty_surface_list_is_refused` | routers._base.x__expose #19, routers._base.x__expose #20, routers._base.x__expose #22, routers._base.x__expose #23 … (10) |
| `routers/test_verb_surfaces.py::test_an_unknown_surface_is_refused_at_declaration` | routers._base.x__expose #1, routers._base.x__expose #10, routers._base.x__expose #11, routers._base.x__expose #12 … (23) |
| `routers/test_verb_surfaces.py::test_known_surfaces_mount_in_canonical_order` | routers._base.x__expose #18, routers._base.x__expose #27, routers._base.x__expose #28, routers._base.x__expose #29 … (16) |
| `services/test_feedback_store.py::test_recent_audit_window_is_embedded_as_a_trail` | services.feedback_store.xǁFeedbackStoreǁ__init__ #2, services.feedback_store.xǁFeedbackStoreǁ_recent_audit #14, services.feedback_store.xǁFeedbackStoreǁ_recent_audit #15, services.feedback_store.xǁFeedbackStoreǁ_recent_audit #3 … (9) |
| `services/test_feedback_store.py::test_write_produces_a_feedback_file_with_envelope_and_prose` | services.feedback_store.xǁFeedbackStoreǁ_render_body #3, services.feedback_store.xǁFeedbackStoreǁ_render_body #6, services.feedback_store.xǁFeedbackStoreǁwrite #21, services.feedback_store.xǁFeedbackStoreǁwrite #29 … (7) |
| `services/history/test_history_write_path.py::test_feedback_is_committed` | app.x_build_components #176, app.x_build_components #181, routers.meta.xǁMetaRouterǁ__init__ #5 (3) |
| `test_cli_verbs.py::test_not_found_exits_input_code_with_stderr` | cli.verbs.x__render_error #30, cli.verbs.x__render_error #32 (2) |


## surface: deletable by mutation, kept on judgement

- Snapshot, schema parameter names, verb surfaces, docstrings (not mutated): `contracts/test_mcp_tool_list.py` (`committed_snapshot`, `routable_bind_hides_attach…`), `contracts/test_mcp_vocabulary.py::test_no_input_schema_names_a_storage_word`, `routers/entity/test_wire_type_param.py` (3), `routers/admin/test_admin_feedback_list.py::test_feedback_list_is_cli_only_off_the_mcp_surface`, `test_fastmcp_server.py` (`every_tool_has_a_description`, `tool_descriptions_name_only_tools…`, `internal_server_exposes_the_full_loopback_surface`, `internal_surface_is_wider…`), `test_mcp_resources.py` (`resources_are_mcp_only_and_additive`, `the_intro_tool_stays`, `three_resource_tiers_compose`).
- Pack YAML: `test_lean_l0_ontology.py::test_where_to_look_is_gone_from_every_tier`, `test_kernel_only_profile.py::test_intro_works_on_kernel_only_vault…`.
- Privacy boundary: `contracts/test_privacy.py::test_sensitive_never_unprompted`.
- Process boundary: `core/vault/test_owner_lock.py::test_a_second_process_refuses_with_owner_conflict`.
- The first run also listed 14 `core/test_uri.py` tests, `core/test_entity.py` and `core/test_link.py`; after stage A credited runs that could not finish (42 `EntityURI.__post_init__` mutants rename parametrized tests), they are keepers, and they are pure logic anyway.

## history: deleted, per test

DUP for every row: mutation shows the kept set kills every mutant the test killed. "Covered by" names the
kept tests that killed most of them (the first to fail under `-x`); the last column is those mutants killed
after deleting / all of them.

| test | covered by | mutants |
|---|---|---|
| `routers/admin/test_admin_feedback_list.py::test_a_malformed_since_is_an_input_error_not_a_bug` | `contracts/test_intro_routes.py::test_a_route_asks_in_several_phrasings_and_names_what_a_row_carries`, `contracts/test_mcp_names_resolve.py::test_every_named_identifier_resolves` | 44/44 |
| `routers/discovery/test_ontology_router.py::test_describe_unknown_raises` | `contracts/test_intro_routes.py::test_a_route_asks_in_several_phrasings_and_names_what_a_row_carries`, `core/test_cursor.py::test_paging_to_the_end_yields_every_row_once` | 10/10 |
| `services/audit/test_audit_middleware.py::test_a_keyboard_interrupt_is_recorded_the_same_way` | `contracts/test_intro_routes.py::test_a_route_asks_in_several_phrasings_and_names_what_a_row_carries`, `routers/admin/test_admin_router.py::test_audit_log_readback` | 71/71 |
| `services/audit/test_audit_middleware.py::test_failed_call_still_logs_with_error_label` | `contracts/test_intro_routes.py::test_a_route_asks_in_several_phrasings_and_names_what_a_row_carries`, `routers/admin/test_admin_router.py::test_audit_log_readback` | 83/83 |
| `services/audit/test_audit_middleware.py::test_single_entry_per_successful_call` | `contracts/test_intro_routes.py::test_a_route_asks_in_several_phrasings_and_names_what_a_row_carries`, `routers/admin/test_admin_router.py::test_audit_log_readback` | 80/80 |
| `services/audit/test_audit_store.py::test_a_read_only_store_appends_nothing` | `contracts/test_intro_routes.py::test_a_route_asks_in_several_phrasings_and_names_what_a_row_carries`, `contracts/test_mcp_vocabulary.py::test_no_result_carries_a_kay_uri` | 39/39 |
| `services/audit/test_audit_store.py::test_a_time_window_filters_in_time_order` | `contracts/test_intro_routes.py::test_a_route_asks_in_several_phrasings_and_names_what_a_row_carries`, `contracts/test_mcp_vocabulary.py::test_no_result_carries_a_kay_uri` | 40/40 |
| `services/audit/test_audit_store.py::test_a_torn_last_line_is_skipped` | `contracts/test_mcp_vocabulary.py::test_no_result_carries_a_kay_uri`, `routers/admin/test_admin_router.py::test_audit_log_lists_a_time_window` | 30/30 |
| `services/audit/test_audit_store.py::test_a_window_stops_at_the_first_older_file` | `contracts/test_intro_routes.py::test_a_route_asks_in_several_phrasings_and_names_what_a_row_carries`, `routers/admin/test_admin_router.py::test_audit_log_lists_a_time_window` | 40/40 |
| `services/audit/test_audit_store.py::test_newest_first_and_limit` | `contracts/test_mcp_vocabulary.py::test_no_result_carries_a_kay_uri`, `contracts/test_intro_routes.py::test_a_route_asks_in_several_phrasings_and_names_what_a_row_carries` | 44/44 |
| `services/audit/test_audit_store.py::test_no_log_yet_reads_empty` | `contracts/test_mcp_vocabulary.py::test_no_result_carries_a_kay_uri`, `contracts/test_fixture_shape.py::test_every_entity_is_a_graph_node` | 15/15 |
| `services/audit/test_audit_store.py::test_reads_span_the_retained_files` | `contracts/test_intro_routes.py::test_a_route_asks_in_several_phrasings_and_names_what_a_row_carries`, `contracts/test_mcp_vocabulary.py::test_no_result_carries_a_kay_uri` | 43/43 |
| `services/audit/test_audit_trace_context.py::test_a_nested_verb_reuses_the_outer_trace` | `contracts/test_intro_routes.py::test_a_route_asks_in_several_phrasings_and_names_what_a_row_carries`, `contracts/test_mcp_vocabulary.py::test_no_result_carries_a_kay_uri` | 77/77 |
| `services/audit/test_audit_trace_context.py::test_audit_rows_are_schema_version_3_with_session_id` | `contracts/test_intro_routes.py::test_a_route_asks_in_several_phrasings_and_names_what_a_row_carries`, `routers/admin/test_admin_router.py::test_audit_log_readback` | 72/72 |
| `services/audit/test_audit_trace_context.py::test_no_call_context_outside_a_verb` | `contracts/test_intro_routes.py::test_a_route_asks_in_several_phrasings_and_names_what_a_row_carries`, `contracts/test_mcp_names_resolve.py::test_every_named_identifier_resolves` | 44/44 |
| `services/audit/test_audit_trace_context.py::test_off_any_request_the_principal_is_cli` | `contracts/test_intro_routes.py::test_a_route_asks_in_several_phrasings_and_names_what_a_row_carries`, `routers/admin/test_admin_router.py::test_audit_log_readback` | 80/80 |
| `services/audit/test_audit_trace_context.py::test_the_verb_sees_the_trace_id_its_audit_row_carries` | `contracts/test_intro_routes.py::test_a_route_asks_in_several_phrasings_and_names_what_a_row_carries`, `contracts/test_mcp_vocabulary.py::test_no_result_carries_a_kay_uri` | 77/77 |
| `services/history/test_history.py::test_a_failing_commit_never_fails_the_write` | `routers/admin/test_admin_history.py::test_sync_merges_the_remote_reindexes_and_pushes`, `routers/admin/test_admin_verify_attachments.py::test_backfill_records_missing_hashes_in_one_commit` | 69/69 |
| `services/history/test_history.py::test_a_note_about_tokens_commits` | `routers/admin/test_admin_history.py::test_sync_merges_the_remote_reindexes_and_pushes`, `routers/admin/test_admin_verify_attachments.py::test_backfill_records_missing_hashes_in_one_commit` | 68/68 |
| `services/history/test_history.py::test_a_vault_that_is_not_a_repository_records_nothing` | `routers/admin/test_admin_history.py::test_a2kay_sync_with_a_server_running_asks_the_server`, `services/files/test_watcher_stamp.py::test_a_pulled_file_is_not_stamped` | 7/7 |
| `services/history/test_history.py::test_a_vault_with_no_repository_is_untracked` | `routers/admin/test_admin_history.py::test_a2kay_sync_with_a_server_running_asks_the_server`, `services/files/test_watcher_stamp.py::test_a_pulled_file_is_not_stamped` | 7/7 |
| `services/history/test_history.py::test_git_sees_a_rename_in_a_recorded_move` | `routers/admin/test_admin_history.py::test_sync_merges_the_remote_reindexes_and_pushes`, `routers/admin/test_admin_verify_attachments.py::test_backfill_records_missing_hashes_in_one_commit` | 68/68 |
| `services/history/test_history.py::test_record_commits_exactly_the_changed_paths` | `routers/admin/test_admin_history.py::test_sync_merges_the_remote_reindexes_and_pushes`, `routers/admin/test_admin_verify_attachments.py::test_backfill_records_missing_hashes_in_one_commit` | 68/68 |
| `services/history/test_history.py::test_record_skips_an_empty_commit` | `routers/admin/test_admin_history.py::test_sync_merges_the_remote_reindexes_and_pushes`, `routers/admin/test_admin_verify_attachments.py::test_backfill_records_missing_hashes_in_one_commit` | 39/39 |
| `services/history/test_history_sync.py::test_a_failed_fetch_never_takes_the_write_scope` | `routers/admin/test_admin_history.py::test_a2kay_sync_with_a_server_running_asks_the_server`, `services/history/test_history_lfs.py::test_a_missing_lfs_object_skips_the_merge_and_locks_nothing` | 101/101 |
| `services/history/test_history_sync.py::test_a_vault_with_no_upstream_commits_locally_and_says_so` | `routers/admin/test_admin_history.py::test_a2kay_sync_with_a_server_running_asks_the_server`, `services/history/test_history_sync.py::test_refused_credentials_alert_at_once_and_stop_retrying` | 66/66 |
| `services/history/test_history_sync.py::test_push_now_sends_new_commits` | `routers/admin/test_admin_history.py::test_a2kay_sync_with_a_server_running_asks_the_server`, `routers/admin/test_admin_history.py::test_push_runs_one_attempt_now` | 86/86 |
| `services/history/test_history_sync.py::test_remote_off_contacts_nothing` | `routers/admin/test_admin_history.py::test_a2kay_sync_with_a_server_running_asks_the_server`, `usecases/test_history.py::test_with_sync_turned_off_the_remote_is_never_contacted` | 69/69 |
| `services/history/test_history_sync.py::test_the_service_pushes_about_30_seconds_after_the_last_commit` | `routers/admin/test_admin_history.py::test_a2kay_sync_with_a_server_running_asks_the_server`, `usecases/test_history.py::test_a_local_commit_is_pushed_about_30_seconds_after_it_was_made` | 67/67 |
| `services/history/test_history_sync.py::test_the_service_syncs_when_asked_through_the_request_file` | `routers/admin/test_admin_history.py::test_a2kay_sync_with_a_server_running_asks_the_server`, `services/history/test_history_sync.py::test_refused_credentials_alert_at_once_and_stop_retrying` | 131/131 |
| `test_read_only_verbs.py::test_a_write_verb_may_call_a_read_verb` | `contracts/test_intro_routes.py::test_a_route_asks_in_several_phrasings_and_names_what_a_row_carries`, `contracts/test_mcp_names_resolve.py::test_every_named_identifier_resolves` | 45/45 |

## history: kept, because mutation showed they are unique

| kept test | mutants only it kills |
|---|---|
| `services/audit/test_audit_middleware.py::test_a_cancelled_verb_is_not_logged_as_a_bug` | services.audit_middleware.x__result_label #4 (1) |
| `services/audit/test_audit_middleware.py::test_async_verb_records_one_entry` | services.audit_middleware.x_audited #5, services.audit_middleware.x_audited #6, services.audit_middleware.x_audited #7 (3) |
| `services/audit/test_audit_middleware.py::test_attach_redacts_binary_and_extra_keys` | services.audit_middleware.x__redact_args #2 (1) |
| `services/audit/test_audit_middleware.py::test_decorator_is_noop_when_self_has_no_emitter` | services.audit_middleware.x__emitter_from_self #9, services.audit_middleware.x_audited #12, services.audit_middleware.x_audited #13, services.audit_middleware.x_audited #14 … (5) |
| `services/audit/test_audit_store.py::test_an_append_writes_one_line_with_every_field` | services.audit_store.xǁAuditEntryǁline #10, services.audit_store.xǁAuditEntryǁline #11, services.audit_store.xǁAuditEntryǁline #12, services.audit_store.xǁAuditEntryǁline #13 … (7) |
| `services/audit/test_audit_store.py::test_filters_by_verb_principal_and_result_prefix` | services.audit_store.xǁAuditStoreǁquery #18, services.audit_store.xǁAuditStoreǁquery #21, services.audit_store.xǁAuditStoreǁquery #35, services.audit_store.xǁAuditStoreǁquery #37 … (5) |
| `services/history/test_history.py::test_a_later_success_clears_degraded` | services.history.xǁGitHistoryǁ_commit #27 (1) |
| `services/history/test_history.py::test_a_locked_index_degrades_history_and_leaves_the_lock` | services.history.xǁGitHistoryǁ_commit #10, services.history.xǁGitHistoryǁ_commit #11, services.history.xǁGitHistoryǁ_commit #12, services.history.xǁGitHistoryǁ_commit #26 … (18) |
| `services/history/test_history.py::test_a_post_commit_hook_never_fires` | services.history.xǁGitHistoryǁ_commit_paths #14, services.history.xǁGitHistoryǁ_commit_paths #7 (2) |
| `services/history/test_history.py::test_a_recorded_commit_carries_the_author_and_the_principal_trailer` | services.history.x__author #1, services.history.x__author #3, services.history.x__author #4, services.history.x__author #5 … (11) |
| `services/history/test_history.py::test_a_refused_path_is_not_staged_and_the_rest_commits` | services.history.xǁGitHistoryǁhealth #13, services.history.xǁGitHistoryǁhealth #5 (2) |
| `services/history/test_history.py::test_record_dirty_over_each_status_shape` | services.history.xǁGitHistoryǁrecord_dirty #33, services.history.xǁGitHistoryǁrecord_dirty #6 (2) |
| `services/history/test_history.py::test_record_dirty_stages_what_the_selector_keeps` | services.history.xǁGitHistoryǁrecord_dirty #31 (1) |
| `services/history/test_history.py::test_record_writes_subject_trailers_author_and_committer` | services.history.xǁGitHistoryǁrecord #10 (1) |
| `services/history/test_history_sync.py::test_a_merge_that_would_overwrite_a_local_file_is_blocked_and_changes_nothing` | services.history.xǁGitHistoryǁrecord_dirty #36, services.history_sync.x_sync_result #4, services.history_sync.x_sync_result #5, services.history_sync.xǁHistorySyncǁ_alerts #7 … (5) |
| `services/history/test_history_sync.py::test_a_rejected_push_asks_for_a_sync_and_the_sync_pushes` | services.history_sync.xǁHistorySyncǁ__init__ #22, services.history_sync.xǁHistorySyncǁ_failed #11, services.history_sync.xǁHistorySyncǁ_failed #12, services.history_sync.xǁHistorySyncǁsync #55 … (5) |
| `services/history/test_history_sync.py::test_a_short_outage_raises_no_alert_a_long_one_does` | services.history_sync.xǁHistorySyncǁ_alerts #19 (1) |
| `test_menubar_state_view.py::test_a_merge_conflict_gets_a_line_and_leaves_the_daemon_glyph_alone` | services.history_sync.x_alert_text #1, services.history_sync.x_alert_text #3 (2) |
| `test_preservation_surfaces.py::test_result_label_ok_warn_error` | services.audit_middleware.x__result_label #13, services.audit_middleware.x__result_label #14, services.audit_middleware.x__result_label #15, services.audit_middleware.x__result_label #18 … (14) |


## history: deletable by mutation, kept on judgement

- Pure logic (§3b.4): the five `refused()` tables in `services/history/test_history.py`, `services/files/test_watcher_classify.py::test_a_kind_definition_is_an_ontology_change`, `test_menubar_state_view.py::test_a_short_offline_spell…`.
- Documented table: `test_a_shape_a_verb_emits_is_committed_or_refused` and `test_real_git_commits_what_the_recording_history_records` (the path-shape table `tests/usecases/README.md` sends new path kinds to).
- Git environment: `test_record_commits_with_no_git_identity_configured`, `test_record_ignores_a_failing_pre_commit_hook` (the suite runs git with an identity and hooks off; mutmut does not remove a flag from an argument list).
- Test harness, not `src`: `test_the_scenario_invariant_names_a_refused_path…` (checks `tests/_history.py`).
- Privacy: `services/audit/test_audit_middleware.py::test_body_and_frontmatter_redacted_by_default`.
- Question catalogue (data): `contracts/test_questions.py::test_one_call_answers`.

## jobs: deleted, per test

DUP for every row: mutation shows the kept set kills every mutant the test killed. "Covered by" names the
kept tests that killed most of them (the first to fail under `-x`); the last column is those mutants killed
after deleting / all of them.

| test | covered by | mutants |
|---|---|---|
| `services/jobs/test_history.py::test_rows_survive_a_reopen` | `routers/admin/test_admin_jobs.py::test_run_job_happy_path_no_llm_no_provider`, `routers/admin/test_admin_jobs.py::test_job_status_unknown` | 52/52 |
| `services/jobs/test_history.py::test_unknown_job_returns_none` | `services/jobs/test_job_kinds.py::test_the_scheduler_skips_a_job_whose_kind_is_missing`, `routers/admin/test_admin_jobs.py::test_job_status_unknown` | 21/21 |
| `services/jobs/test_loopback_ctx.py::test_attachment_bytes_round_trip_the_spoke_as_bytes` | `services/jobs/test_job_reads.py::test_loopback_ctx_reads_edges_and_searches_over_the_spoke`, `services/jobs/test_loopback_ctx.py::test_attachment_routes_to_entity_attachment_bounded_by_the_store` | 19/19 |
| `services/jobs/test_loopback_ctx.py::test_jobcontext_write_distilled_delegates_to_entity_router` | `routers/admin/test_admin_jobs.py::test_run_job_happy_path_no_llm_no_provider`, `services/jobs/test_loopback_ctx.py::test_both_backends_return_the_same_model` | 8/8 |
| `services/jobs/test_loopback_ctx.py::test_write_verbs_route_to_canonical_names` | `services/jobs/test_job_reads.py::test_loopback_ctx_reads_edges_and_searches_over_the_spoke`, `services/jobs/test_loopback_ctx.py::test_link_values_and_unresolved_mentions_rehydrate_to_the_direct_shape` | 22/22 |
| `services/jobs/test_manifest.py::test_a_malformed_timeout_does_not_take_down_the_directory` | `routers/admin/test_admin_jobs.py::test_list_jobs_reports_valid_and_invalid`, `routers/admin/test_admin_jobs.py::test_run_job_happy_path_no_llm_no_provider` | 22/22 |
| `services/jobs/test_manifest.py::test_computed_metadata_is_rejected` | `routers/admin/test_admin_jobs.py::test_list_jobs_reports_valid_and_invalid` | 11/11 |
| `services/jobs/test_manifest.py::test_discover_empty_dir` | `routers/admin/test_admin_jobs.py::test_list_jobs_reports_valid_and_invalid` | 3/3 |
| `services/jobs/test_manifest.py::test_metadata_read_from_an_annotated_assignment` | `routers/admin/test_admin_jobs.py::test_list_jobs_reports_valid_and_invalid`, `test_bootstrap.py::test_install_bundles_profile_regen_job_present_but_untrusted` | 26/26 |
| `services/jobs/test_manifest_resource_limits.py::test_absent_resource_limits_defaults_to_empty` | `routers/admin/test_admin_jobs.py::test_list_jobs_reports_valid_and_invalid` | 19/19 |
| `services/jobs/test_manifest_resource_limits.py::test_malformed_resource_limits_entries_are_dropped` | `routers/admin/test_admin_jobs.py::test_list_jobs_reports_valid_and_invalid` | 19/19 |
| `services/jobs/test_scheduler.py::test_a_burst_during_a_run_coalesces_into_one_run` | `services/jobs/test_scheduler.py::test_an_event_during_a_run_queues_one_more_run`, `services/jobs/test_job_kinds.py::test_the_scheduler_skips_a_job_whose_kind_is_missing` | 118/118 |
| `services/jobs/test_scheduler.py::test_a_job_that_waits_for_a_slot_still_runs` | `services/jobs/test_job_kinds.py::test_the_scheduler_skips_a_job_whose_kind_is_missing`, `routers/admin/test_admin_jobs.py::test_run_job_happy_path_no_llm_no_provider` | 121/121 |
| `services/jobs/test_scheduler.py::test_matching_event_fires_job_once_off_loop_and_records` | `routers/admin/test_admin_jobs.py::test_run_job_happy_path_no_llm_no_provider`, `services/jobs/test_job_kinds.py::test_the_scheduler_skips_a_job_whose_kind_is_missing` | 131/131 |
| `services/jobs/test_scheduler.py::test_non_matching_event_fires_nothing` | `routers/admin/test_admin_jobs.py::test_job_status_unknown`, `services/jobs/test_job_kinds.py::test_the_scheduler_skips_a_job_whose_kind_is_missing` | 16/16 |
| `services/jobs/test_scheduler.py::test_reactive_trigger_threads_changed_node_uri_as_args` | `services/jobs/test_scheduler.py::test_an_event_during_a_run_queues_one_more_run`, `services/jobs/test_job_kinds.py::test_the_scheduler_skips_a_job_whose_kind_is_missing` | 103/103 |
| `services/jobs/test_scheduler.py::test_scheduled_backstop_passes_no_args` | `services/jobs/test_job_kinds.py::test_the_scheduler_skips_a_job_whose_kind_is_missing`, `routers/admin/test_admin_jobs.py::test_list_jobs_reports_valid_and_invalid` | 80/80 |
| `services/jobs/test_scheduler.py::test_service_is_inert_without_an_internal_spoke` | `routers/admin/test_admin_jobs.py::test_job_status_unknown` | 11/11 |

## jobs: kept, because mutation showed they are unique

| kept test | mutants only it kills |
|---|---|
| `core/writes/test_leases.py::test_mint_resolves_to_scoped_principal` | core.writes.leases.xǁLeaseRegistryǁmint #2, core.writes.leases.xǁLeaseRegistryǁmint #3, core.writes.leases.xǁLeaseRegistryǁmint #5, core.writes.leases.xǁLeaseRegistryǁmint #9 (4) |
| `services/jobs/test_history.py::test_last_returns_the_most_recent_row` | services.jobs.history.xǁRunHistoryStoreǁlast_run_at #1, services.jobs.history.xǁRunHistoryStoreǁlast_run_at #16, services.jobs.history.xǁRunHistoryStoreǁlast_run_at #18, services.jobs.history.xǁRunHistoryStoreǁlast_run_at #19 … (9) |
| `services/jobs/test_history.py::test_record_then_last_roundtrips` | services.jobs.history.x__row_to_run #1, services.jobs.history.x__row_to_run #10, services.jobs.history.x__row_to_run #11, services.jobs.history.x__row_to_run #19 … (18) |
| `services/jobs/test_job_reads.py::test_direct_ctx_searches_through_the_search_router` | jobsdk.ctx.xǁJobContextǁ__init__ #5, jobsdk.ctx.xǁJobContextǁsearch #10, jobsdk.ctx.xǁJobContextǁsearch #11, jobsdk.ctx.xǁJobContextǁsearch #12 … (16) |
| `services/jobs/test_loopback_ctx.py::test_attachment_routes_to_entity_attachment_bounded_by_the_store` | jobsdk.ctx.xǁLoopbackCtxǁattachment #10, jobsdk.ctx.xǁLoopbackCtxǁattachment #11, jobsdk.ctx.xǁLoopbackCtxǁattachment #12, jobsdk.ctx.xǁLoopbackCtxǁattachment #13 … (15) |
| `services/jobs/test_loopback_ctx.py::test_both_backends_return_the_same_model` | jobsdk.ctx.xǁLoopbackCtxǁdelete #11, jobsdk.ctx.xǁLoopbackCtxǁdelete #12, jobsdk.ctx.xǁLoopbackCtxǁdelete #2, jobsdk.ctx.xǁLoopbackCtxǁdelete #3 … (7) |
| `services/jobs/test_loopback_ctx.py::test_both_backends_return_the_same_model` | jobsdk.ctx.xǁJobContextǁsearch #18 (1) |
| `services/jobs/test_loopback_ctx.py::test_both_backends_return_the_same_model` | jobsdk.ctx.xǁJobContextǁwrite_distilled #1, jobsdk.ctx.xǁJobContextǁwrite_distilled #3, jobsdk.ctx.xǁJobContextǁwrite_distilled #4, jobsdk.ctx.xǁLoopbackCtxǁwrite_distilled #1 … (7) |
| `services/jobs/test_loopback_ctx.py::test_create_maps_to_entity_create_and_rehydrates` | jobsdk.ctx.xǁLoopbackCtxǁcreate #10 (1) |
| `services/jobs/test_loopback_ctx.py::test_link_values_and_unresolved_mentions_rehydrate_to_the_direct_shape` | jobsdk.ctx.xǁLoopbackCtxǁcreate #11, jobsdk.ctx.xǁLoopbackCtxǁcreate #12, jobsdk.ctx.xǁLoopbackCtxǁcreate #2, jobsdk.ctx.xǁLoopbackCtxǁcreate #3 … (21) |
| `services/jobs/test_loopback_ctx.py::test_list_rehydrates_a_page_so_dot_items_is_the_list` | jobsdk.ctx.xǁLoopbackCtxǁlist #2, jobsdk.ctx.xǁLoopbackCtxǁlist #3, jobsdk.ctx.xǁLoopbackCtxǁlist #5, jobsdk.ctx.xǁLoopbackCtxǁlist #6 … (19) |
| `services/jobs/test_loopback_ctx.py::test_read_maps_to_entity_read_and_rehydrates_model` | jobsdk.ctx.xǁLoopbackCtxǁread #12, jobsdk.ctx.xǁLoopbackCtxǁread #13, jobsdk.ctx.xǁLoopbackCtxǁread #9 (3) |
| `services/jobs/test_loopback_ctx.py::test_write_distilled_routes_to_canonical_verb` | jobsdk.ctx.xǁLoopbackCtxǁwrite_distilled #3 (1) |
| `services/jobs/test_manifest.py::test_an_empty_schedule_or_model_is_no_value` | services.jobs.manifest.x__record #23, services.jobs.manifest.x__record #24 (2) |
| `services/jobs/test_manifest.py::test_missing_metadata_is_invalid` | services.jobs.manifest.x__record #10, services.jobs.manifest.x__record #14, services.jobs.manifest.x__record #17 (3) |
| `services/jobs/test_runner.py::test_timeout_kills_and_reports` | services.jobs.runner.x_execute_job_subprocess #14, services.jobs.runner.x_execute_job_subprocess #24, services.jobs.runner.x_execute_job_subprocess #32, services.jobs.runner.x_execute_job_subprocess #38 … (13) |
| `services/jobs/test_scheduler.py::test_an_event_during_a_run_queues_one_more_run` | services.jobs.scheduler.xǁJobSchedulerǁ__init__ #10, services.jobs.scheduler.xǁJobSchedulerǁ_dispatch #18, services.jobs.scheduler.xǁJobSchedulerǁ_dispatch #19, services.jobs.scheduler.xǁJobSchedulerǁ_dispatch #20 … (50) |
| `services/jobs/test_scheduler.py::test_due_job_is_dispatched_once_off_loop_and_recorded` | services.jobs.scheduler.xǁJobSchedulerǁ__init__ #5, services.jobs.scheduler.xǁJobSchedulerǁ_dispatch #12, services.jobs.scheduler.xǁJobSchedulerǁ_dispatch #13, services.jobs.scheduler.xǁJobSchedulerǁ_dispatch #14 … (9) |
| `services/jobs/test_scheduler.py::test_jobs_run_on_the_schedulers_own_pool_not_the_default_one` | services.jobs.scheduler.xǁJobSchedulerǁ__init__ #12, services.jobs.scheduler.xǁJobSchedulerǁ__init__ #14, services.jobs.scheduler.xǁJobSchedulerǁ__init__ #16, services.jobs.scheduler.xǁJobSchedulerǁ__init__ #22 … (6) |
| `services/jobs/test_scheduler.py::test_six_due_jobs_never_exceed_the_concurrency_cap` | services.jobs.scheduler.xǁJobSchedulerǁ__init__ #13, services.jobs.scheduler.xǁJobSchedulerǁ__init__ #15 (2) |
| `services/jobs/test_spawner.py::test_each_run_gets_its_own_run_id_on_its_lease` | services.jobs.spawner.xǁJobSpawnerǁrun #15, services.jobs.spawner.xǁJobSpawnerǁrun #18, services.jobs.spawner.xǁJobSpawnerǁrun #19, services.jobs.spawner.xǁJobSpawnerǁrun #20 (4) |
| `services/jobs/test_spawner.py::test_lease_is_minted_for_the_run_and_revoked_after` | core.writes.leases.xǁLeaseRegistryǁ__init__ #1, core.writes.leases.xǁLeaseRegistryǁmint #10, core.writes.leases.xǁLeaseRegistryǁmint #11, core.writes.leases.xǁLeaseRegistryǁmint #6 … (53) |
| `services/jobs/test_spawner_args.py::test_spawner_delivers_args_to_the_job_over_stdin` | services.jobs.spawner.xǁJobSpawnerǁrun #30, services.jobs.spawner.xǁJobSpawnerǁrun #34 (2) |
| `services/jobs/test_spoke_client.py::test_a_stale_version_over_the_spoke_carries_current` | services.jobs.spoke_client.x_rehydrate #31, services.jobs.spoke_client.x_rehydrate #32, services.jobs.spoke_client.x_rehydrate #33, services.jobs.spoke_client.x_rehydrate #34 (4) |
| `services/jobs/test_spoke_client.py::test_a_typed_error_is_raised_in_the_job_as_its_own_class` | services.jobs.spoke_client.x_rehydrate #1, services.jobs.spoke_client.x_rehydrate #11, services.jobs.spoke_client.x_rehydrate #12, services.jobs.spoke_client.x_rehydrate #13 … (28) |
| `services/jobs/test_spoke_client.py::test_check_version_major_mismatch_raises_clear_message` | services.jobs.spoke_client.x_check_version #14, services.jobs.spoke_client.x_check_version #15 (2) |
| `services/jobs/test_spoke_client.py::test_incompatible_serve_version_refused_on_connect` | services.jobs.spoke_client.x__server_version #1, services.jobs.spoke_client.x__server_version #12, services.jobs.spoke_client.x__server_version #13, services.jobs.spoke_client.x__server_version #14 … (13) |
| `services/jobs/test_spoke_client.py::test_invoke_maps_type_id_onto_wire_aliases` | services.jobs.spoke_client.xǁSpokeClientǁ_call #2, services.jobs.spoke_client.xǁSpokeClientǁ_call #3, services.jobs.spoke_client.xǁSpokeClientǁinvoke #10, services.jobs.spoke_client.xǁSpokeClientǁinvoke #2 … (9) |
| `services/jobs/test_triggers.py::test_malformed_triggers_never_match` | services.jobs.triggers.x_trigger_matches #13 (1) |
| `services/jobs/test_triggers.py::test_trigger_matches` | services.jobs.triggers.x_trigger_matches #20 (1) |
| `services/jobs/test_trust.py::test_only_job_files_count` | services.jobs.trust.xǁTrustStoreǁis_trusted #7 (1) |
| `test_jobsdk_dispatch.py::test_loopback_mode_builds_loopbackctx_without_opening_stores` | jobsdk.main.x__build_loopback_ctx #18, jobsdk.main.x__build_loopback_ctx #19, jobsdk.main.x__build_loopback_ctx #5, jobsdk.main.x__build_loopback_ctx #6 … (5) |
| `test_spoke_auth.py::test_live_lease_passes_through` | core.writes.leases.xǁLeaseRegistryǁmint #1, core.writes.leases.xǁLeaseRegistryǁmint #12, core.writes.leases.xǁLeaseRegistryǁresolve #1, transport.spoke_auth.xǁLeaseTokenMiddlewareǁ__init__ #1 … (9) |


## jobs: deletable by mutation, kept on judgement

- Pure logic (§3b.4): `core/writes/test_leases.py::test_revoke_makes_next_call_fail`, `services/jobs/test_job_kinds.py::test_missing_kinds_names_what_is_absent`, `services/jobs/test_spoke_client.py::test_check_version_same_major_ok`, `services/validation/test_validate_input.py::test_closest_ranks_and_cuts_off`.
- Security: job code is never executed when read (`test_metadata_read_without_execution`, `test_resource_limits_read_without_execution`), leases revoked and untrusted vaults refused (`services/jobs/test_spawner.py` ×3, `test_spawner_args.py`), `test_spoke_auth.py::test_revoked_lease_is_401`.
- Process boundary: the other three `services/jobs/test_spoke_client.py` tests (kept in the first pass for the same reason).
- Moving with `anyllm.testing`: `services/llm/test_select_provider.py::test_select_provider_unavailable_translates_to_no_provider`.

## owner: deleted, per test

DUP for every row: mutation shows the kept set kills every mutant the test killed. "Covered by" names the
kept tests that killed most of them (the first to fail under `-x`); the last column is those mutants killed
after deleting / all of them.

| test | covered by | mutants |
|---|---|---|
| `bootstrap/test_pack_install.py::test_a_kind_name_that_is_not_a_plain_word_still_writes_valid_yaml` | `bootstrap/test_pack_install.py::test_clean_slate_installs_only_the_core_kinds`, `bootstrap/test_pack_install.py::test_marker_records_installed_chain` | 16/16 |
| `core/vault/test_config_home.py::test_a_former_config_tree_is_left_alone` | `bootstrap/test_pack_install.py::test_clean_slate_installs_only_the_core_kinds`, `test_client_bridge.py::test_token_header_json_prints_the_instances_header` | 13/13 |
| `core/vault/test_layout.py::test_an_owners_gitattributes_keeps_its_lines_and_gains_a2kays_region` | `contracts/test_fixture_shape.py::test_every_entity_is_a_graph_node`, `bootstrap/test_pack_install.py::test_clean_slate_installs_only_the_core_kinds` | 40/40 |
| `core/vault/test_layout.py::test_an_owners_gitignore_keeps_its_lines_and_gains_a2kays_region` | `contracts/test_fixture_shape.py::test_every_entity_is_a_graph_node`, `bootstrap/test_pack_install.py::test_clean_slate_installs_only_the_core_kinds` | 40/40 |
| `core/vault/test_layout.py::test_config_paths_live_in_vault_dot_a2kay` | `bootstrap/test_pack_install.py::test_clean_slate_installs_only_the_core_kinds` | 5/5 |
| `core/vault/test_layout.py::test_scaffold_never_overwrites_synced_prompt` | `contracts/test_fixture_shape.py::test_every_entity_is_a_graph_node`, `bootstrap/test_pack_install.py::test_clean_slate_installs_only_the_core_kinds` | 19/19 |
| `core/vault/test_layout_git_attributes.py::test_attachment_binaries_route_to_lfs_and_text_does_not` | `contracts/test_fixture_shape.py::test_every_entity_is_a_graph_node`, `bootstrap/test_pack_install.py::test_clean_slate_installs_only_the_core_kinds` | 34/34 |
| `core/vault/test_layout_git_attributes.py::test_rewriting_an_unchanged_region_leaves_the_file_identical` | `contracts/test_fixture_shape.py::test_every_entity_is_a_graph_node`, `bootstrap/test_pack_install.py::test_clean_slate_installs_only_the_core_kinds` | 37/37 |
| `core/vault/test_layout_git_attributes.py::test_the_region_keeps_the_owners_lines` | `contracts/test_fixture_shape.py::test_every_entity_is_a_graph_node`, `bootstrap/test_pack_install.py::test_clean_slate_installs_only_the_core_kinds` | 40/40 |
| `services/graph/test_indexer.py::test_shared_walk_skips_top_level_archive_but_indexes_deep_archive_named_folder` | `contracts/test_fixture_shape.py::test_every_entity_is_a_graph_node`, `services/graph/test_indexer.py::test_top_level_archive_folder_never_yields_a_graph_node` | 28/28 |
| `test_init_only.py::test_building_components_on_a_plain_folder_raises_before_touching_it` | `bootstrap/test_pack_install.py::test_clean_slate_installs_only_the_core_kinds` | 5/5 |

## owner: kept, because mutation showed they are unique

| kept test | mutants only it kills |
|---|---|
| `bootstrap/test_pack_install.py::test_marker_records_installed_chain` | bootstrap.install.x__bootstrap_root #1, bootstrap.install.x__bootstrap_root #2, bootstrap.install.x__bootstrap_root #4, bootstrap.install.x__bootstrap_root #5 … (27) |
| `bootstrap/test_pack_install.py::test_preexisting_user_file_not_clobbered` | bootstrap.install.x_install_bootstrap #58 (1) |
| `core/vault/test_layout.py::test_git_files_written_and_ignore_duckdb` | core.vault.layout.x__write_region #19, core.vault.layout.xǁVaultLayoutǁensure_git_files #13, core.vault.layout.xǁVaultLayoutǁensure_git_files #14, core.vault.layout.xǁVaultLayoutǁensure_git_files #15 … (7) |
| `core/vault/test_layout.py::test_rewriting_the_gitignore_region_is_idempotent` | core.vault.layout.x__write_region #14 (1) |
| `core/vault/test_layout.py::test_scaffold_creates_subtree_and_prompt` | core.vault.layout.xǁVaultLayoutǁscaffold_config #23, core.vault.layout.xǁVaultLayoutǁscaffold_config #24, core.vault.layout.xǁVaultLayoutǁscaffold_config #25, core.vault.layout.xǁVaultLayoutǁscaffold_config #4 (4) |
| `core/vault/test_vault_paths.py::test_config_keys_on_a_directory_not_a_filename` | core.vault.vault_paths.x_is_config #5 (1) |
| `test_attach_recipe.py::test_default_instance_entry_is_the_canonical_a2kay_http_block` | owner.attach_recipe.x_build_attach_entry #5, owner.attach_recipe.x_build_attach_entry #6, owner.attach_recipe.x_build_attach_entry #7, owner.attach_recipe.x_build_attach_entry #8 (4) |
| `test_attach_recipe.py::test_named_instance_gets_a_distinct_server_key_for_coexistence` | owner.attach_recipe.x__server_name #2 (1) |
| `test_attach_recipe.py::test_snippet_inlines_a_given_token_as_pasteable_json` | owner.attach_recipe.x_mcp_json_snippet #20, owner.attach_recipe.x_mcp_json_snippet #22 (2) |
| `test_file_path_same_host_gate.py::test_same_host_predicate` | serve.x_is_same_host #3, serve.x_is_same_host #4, serve.x_is_same_host #5 (3) |
| `test_owner_daemon.py::test_owner_conflict_child_exit_is_reported_not_fatal` | owner.daemon.xǁOwnerDaemonǁ__init__ #10, owner.daemon.xǁOwnerDaemonǁ_apply #1, owner.daemon.xǁOwnerDaemonǁ_apply #10, owner.daemon.xǁOwnerDaemonǁ_apply #11 … (20) |
| `test_owner_daemon.py::test_poll_detects_child_death` | owner.daemon.xǁOwnerDaemonǁ_apply #3, owner.daemon.xǁOwnerDaemonǁ_apply #5, owner.daemon.xǁOwnerDaemonǁ_classify_exit #45, owner.daemon.xǁOwnerDaemonǁ_classify_exit #49 … (5) |
| `test_owner_daemon.py::test_poll_surfaces_version_skew_without_restarting` | owner.daemon.xǁOwnerDaemonǁ_apply #8, owner.daemon.xǁOwnerDaemonǁ_apply #9 (2) |
| `test_owner_daemon.py::test_start_success_transitions_to_up` | owner.daemon.xǁOwnerDaemonǁstart #22 (1) |
| `test_owner_daemon.py::test_stop_is_graceful_then_idle` | owner.daemon.xǁOwnerDaemonǁstop #8 (1) |
| `test_owner_daemon.py::test_supervise_resets_restart_budget_after_recovery` | owner.daemon.xǁOwnerDaemonǁ__init__ #28, owner.daemon.xǁOwnerDaemonǁ_apply #6, owner.daemon.xǁOwnerDaemonǁ_apply #7, owner.daemon.xǁOwnerDaemonǁ_classify_exit #1 … (9) |
| `test_server_token.py::test_token_file_is_0600` | transport.server_token.x__token_path #2, transport.server_token.x__token_path #3 (2) |

## owner: deletable by mutation, kept on judgement

- Pure logic (§3b.4): `core/vault/test_vault_paths.py` (4), `services/files/test_watcher_classify.py` (3), `test_owner_daemon.py::test_child_command_omits_vault_flag_when_unset`, `test_client_bridge.py::test_ensure_up_never_starts_what_launchd_does_not_have`.
- Secrets: `test_server_token.py::test_token_is_minted_once_and_stable`, `test_owner_bridge_cli.py::test_token_prints_a_stable_secret`, `test_attach_recipe.py::test_snippet_resolves_the_real_instance_token…`.
- Git environment: `core/vault/test_layout_git_attributes.py::test_text_attachments_keep_git_default_diff_merge_and_line_endings` (`git check-attr`).
- Verb surface: `routers/discovery/test_meta_feedback.py::test_feedback_is_a_write_verb_on_the_meta_router`.

## B: merged into tables, every domain

Tests in one file that check one function on different inputs became one `pytest.mark.parametrize` test,
with a row per old test and ids that keep the old names. Every assertion survived; where tests differed, the
difference is a column (input, expected value, error code). No product of cases was cut to a subset. Item
counts were checked per file before and after. Some rows gained an assertion their old test lacked (a shared
table checks the same things for every row): `test_type_persistence.py`, `files/test_identity.py`,
`test_pack_install.py`, `jobs/test_loopback_ctx.py`, `jobs/test_spoke_client.py`, `jobs/test_spawner.py`.

| file | functions before → after |
|---|---|
| `core/schema/test_body_policy.py` | 14 → 8 |
| `core/schema/test_meta_schema.py` | 30 → 18 |
| `core/schema/test_field_types.py` | 12 → 9 |
| `core/schema/test_field_schema.py` | 15 → 13 |
| `core/test_vault_placement.py` | 17 → 16 |
| `routers/test_composition_validation.py` | 17 → 14 |
| `routers/admin/test_doctor_content.py` | 10 → 9 |
| `routers/writes/test_double_escaped_body.py` | 7 → 4 |
| `routers/entity/test_entity_router.py` | 20 → 19 |
| `routers/writes/test_links_as_values.py` | 32 → 31 |
| `routers/discovery/test_meta_schema_guard.py` | 5 → 4 |
| `routers/discovery/test_ontology_router.py` | 19 → 15 |
| `routers/discovery/test_query_typed_order.py` | 19 → 16 |
| `routers/entity/test_type_persistence.py` | 4 → 3 |
| `routers/writes/test_update_edits_body.py` | 14 → 13 |
| `routers/writes/test_update_merges_extra.py` | 7 → 6 |
| `routers/writes/test_update_sets.py` | 17 → 13 |
| `services/files/test_identity.py` | 9 → 8 |
| `services/files/test_parse.py` | 6 → 3 |
| `services/jobs/test_runner_args.py` | 6 → 5 |
| `services/search/test_find_filters_never_silent.py` | 4 → 3 |
| `services/search/test_search_index.py` | 24 → 23 |
| `services/search/test_sqlite_store.py` | 23 → 21 |
| `services/validation/test_attachment_rules.py` | 14 → 13 |
| `services/test_bibliography.py` | 17 → 16 |
| `services/entity/test_entity_store.py` | 28 → 26 |
| `services/entity/test_field_type_validation.py` | 15 → 12 |
| `services/validation/test_gate_broken_refs.py` | 9 → 7 |
| `services/graph/test_graph_store.py` | 39 → 31 |
| `services/ontology/test_inline_kinds.py` | 12 → 9 |
| `services/validation/test_kind_conditions.py` | 8 → 7 |
| `services/validation/test_link_checks.py` | 13 → 8 |
| `services/validation/test_required_means_content.py` | 4 → 2 |
| `services/graph/test_upsert_edge_idempotent.py` | 6 → 5 |
| `services/validation/test_validation_gate.py` | 10 → 9 |
| `bootstrap/test_pack_install.py` | 13 → 12 (after deleting) |
| `core/test_link.py` | 17 → 15 |
| `core/test_uri.py` | 14 → 13 |
| `routers/test_verb_surfaces.py` | 3 → 2 |
| `routers/entity/test_wire_type_param.py` | 4 → 3 |
| `services/jobs/test_loopback_ctx.py` | 10 → 9 (after deleting) |
| `services/jobs/test_spawner.py` | 5 → 4 |
| `services/jobs/test_spoke_client.py` | 13 → 11 |
| `services/audit/test_audit_middleware.py` | 7 → 6 (after deleting) |
| `services/graph/test_indexer.py` | 47 → 43 (after deleting) |
| `services/history/test_history.py` | 21 → 18 (after deleting) |
| `services/validation/test_validate_input.py` | 8 → 4 |
| `services/files/test_watcher_classify.py` | 5 → 2 |
| `test_bootstrap.py` | 17 → 16 |
| `test_file_path_same_host_gate.py` | 6 → 5 |
| `test_mcp_resources.py` | 15 → 14 (after deleting) |
| `test_menubar_state_view.py` | 16 → 14 |
| `test_jobsdk_args.py` | 7 → 5 |
| `test_serve_version_skew.py` | 7 → 6 |
| `test_v2_kinds.py` | 22 → 17 |

No Gherkin Scenario Outline was added: no merge group was a use case. No pairwise cover was applied in this
pass: no full product matrix was found outside the `index` find matrix.

## Expected to cut, kept

- **Pure logic** (§3b.4) was kept even where mutation showed it redundant: 29 functions over the five
  domains (`core/vault/test_attachments.py`, `core/vault/test_vault_paths.py`, the `refused()` tables, …). The owner rule
  deletes what mutation proves redundant; §3b.4 says pure tests stay. This pass followed §3b.4. The first
  `surface` run also listed 16 tests in `core/test_uri.py`, `core/test_entity.py` and `core/test_link.py`;
  the re-run made them keepers.
- **Contracts mutation cannot see**: snapshots, schema names, surfaces, docstrings, YAML, secrets, process and
  git boundaries (lists above).
- **`owner` kept most**: 53 of 83 candidates are mutation keepers. Its scenarios mostly start a server in a
  child process (`subprocess`, left out), so the kept set reaches few `owner` lines.

## Cost (container, 12 workers)

| domain | mutants | wall, first run |
|---|---|---|
| attachments | 211 | 3 min |
| surface | 2,036 | 38 min |
| history | 1,217 | 66 min |
| jobs | 1,240 | 13 min |
| owner | 536 | 36 min |

A repeat after test edits re-ran only mutants whose tests changed: the `surface` and `history` re-runs took
25 and 15 min, nearly all of it stage B over files the merges had touched. Stage B is the cost: scenarios
reach most lines, so a mutant runs 180–675 kept tests where its candidates were 3–14.

Not proven by this pass: tests marked `model`, `macos`, `net`, `slow` or `subprocess`. The proof covers only
the domain's own modules; a test's unique kill in another domain's module would not be seen.


# Pure-logic cut

Owner decision (2026-10-10): §3b.4 ("pure-logic unit tests stay") is dropped. A pure test the third pass
proved redundant by mutation is deleted, except the five `refused()` path-shape tables in
`services/history/test_history.py` (design.md §3a-revised item 3) and the `core/test_uri.py`, `test_entity.py`,
`test_link.py` keepers. Each test below is listed as deletable in its domain's `.prune/<domain>/report.md`.

Deleted (25 tests):

- attachments: `core/vault/test_attachments.py` (`test_a_plain_basename_is_kept`, `test_an_in_tree_reference_resolves`,
  `test_an_unknown_extension_is_refused`, `test_text_names`, `test_binary_names`); `services/files/test_projection.py`
  (`test_render_region_high_fidelity_has_no_callout`, `test_render_stub_body_prepends_callout`,
  `test_replace_region_appends_when_absent`, `test_replace_region_is_idempotent`,
  `test_replace_region_replaces_content_and_preserves_outside`).
- history: `services/files/test_watcher_classify.py` row `a_kind_definition_is_an_ontology_change`;
  `test_menubar_state_view.py::test_a_short_offline_spell_is_not_an_alert_a_day_long_one_is`.
- jobs: `core/writes/test_leases.py::test_revoke_makes_next_call_fail`,
  `services/jobs/test_job_kinds.py::test_missing_kinds_names_what_is_absent`,
  `services/jobs/test_spoke_client.py::test_check_version_same_major_ok`,
  `services/validation/test_validate_input.py::test_closest_ranks_and_cuts_off`.
- owner: `core/vault/test_vault_paths.py` (`test_the_walk_predicate`, `test_archive_keys_on_the_first_segment_only`,
  `test_a_derived_sibling_only_ever_appends`, `test_a_derived_file_is_never_indexable`);
  `services/files/test_watcher_classify.py` rows `an_entity_file_is_an_entity_change` and
  `a_vault_that_lives_under_a_dot_directory_is_still_watched`, and
  `test_other_config_and_derived_files_are_ignored`; `test_owner_daemon.py::test_child_command_omits_vault_flag_when_unset`;
  `test_client_bridge.py::test_ensure_up_never_starts_what_launchd_does_not_have`.

The watcher table kept one row (not a candidate), now the plain test `test_a_path_outside_the_vault_is_ignored`.
Four imports left unused were removed; no helper or file became unused.

Unit suite, same scope as the third pass's totals (items counted by `pytest --collect-only`):

| | test functions | lines | pytest items |
|---|---|---|---|
| before | 1,794 | 36,982 | 2,309 |
| after | 1,772 | 36,779 | 2,268 |
| **change** | **−22** | **−203** | **−41** |


# Fourth pass (stopped): `entities` and `index` in the container

Stopped on an owner decision (2026-10-10): `create` and `update` are about to be split, which changes the
`entities` modules and voids their mutants. No test was deleted. Unit suite unchanged at 1,772 test functions,
36,779 lines, 2,268 pytest items (the pure-logic cut's after; counted the same way, items in the container).

## What ran

`scripts/prune/run.py` in the test image, `exclude_marks` and `skip` as in `domains.toml`. Image and volumes
carried a suffix (`TEST_IMAGE=… PRUNE_VOLUMES=… just prune …`, new in the justfile) so a second worktree's
container jobs could run beside it. Load: one or two other containers ran the whole time, at 130–850% CPU
on a 14-core machine; every rate below carries that.

| domain | owned unit tests | candidates | kept selection (scenarios) | mutants | candidate tests per mutant: mean / median |
|---|---|---|---|---|---|
| entities | 1,143 | 1,026 | 780 (158) | 5,717 | 160 / 22 |
| index | 552 | 505 | 1,108 (158) | 7,384 | 69 / 42 |

The research estimate was 828 and 413 candidates. The third pass's domains ran 3–14 tests per mutant in
stage A; here the core modules (`core/entity.py`, `document`, `frontmatter_io`, `field_types`) are reached
by about half of all candidates, so a few hundred mutants run 400–560 tests each.

Three orders were tried on `entities`:

| order | progress | rate |
|---|---|---|
| stage A without `-x` (the third pass's script) | 0 of 5,717 mutants after 25 min | the first mutants ran 562 candidates each, ~10 min per mutant |
| stage B first (kept set, `-x`), A on its survivors | 800 of 4,983 in 63 min | 551 killed, 230 survived (29%), 19 errors; a survivor runs its whole kept set (mean 124 tests, scenarios among them), 6+ min each |
| **stage A with `-x` first**, B on K, A without `-x` on L only | 3,000 of 5,717 in 163 min | 2,166 killed (72%), 834 survived; 124 tests per mutant mean, median 20; 3.3 s wall per mutant at 12 workers |

`index` ran stage A with `-x` at 4 workers beside it: 600 of 7,384 mutants, 424 killed, 176 survived,
37 tests per mutant mean, ~5 s wall per mutant. One test fails with no mutant live and was left out:
`contracts/test_mcp_names_resolve.py::test_every_named_identifier_resolves` (it scans `src/`).

Candidate tests cost about half a kept test (junit durations from the contexts run: mean 1.9 s against
3.3 s, medians 1.0 s and 2.2 s), which is why A-first with `-x` wins: a mutant no candidate kills pays one
candidate run and never reaches the kept set; a killed one stops at its first failing candidate.

## Partial results

None is worth keeping. The per-mutant caches sit in the `a2kay-prune-ei-*` volumes, keyed by each mutant's
diff and its tests' files; the split rewrites the `entities` modules, and many `index` candidates go through
`create`/`update`. Drop the volumes (`docker volume rm $(docker volume ls -q | grep a2kay-prune-ei)`) and
the `a2kay-test-ei` image.

## What the next run should change

- **Keep A-first with `-x`** (now in `run.py`): stage A with `-x` on every mutant gives K; B with `-x` on K
  gives L; only L re-runs its candidates without `-x`, to name every killer for the greedy cover. L and K mean
  what they meant in the third pass. Projected for `entities` at this load: stage A ~5 h, B mostly cheap
  (72% of A's kills; most die on the first kept test), then L.
- **Run alone.** Two prune runs plus another agent's container on 14 cores gave each test process well under
  a core. The rate above is not the machine's.
- **Fallback if L is large:** skip L's full re-run and credit the one candidate A's `-x` run named. The cover
  is still valid, only not minimal; say so in the ledger.
- **Consider splitting the domain** after the `create`/`update` split: mutating the core modules only once,
  with their own small candidate set, would take the 400–560-test tail out of `entities` and `index` alike.
- The research estimate of deletable tests (150–310) stands unproven.

# Fourth pass (subprocess coverage), dry run — stopped

Stopped by owner decision (2026-10-10): a create/update refactor comes first. The tooling stays; the `jobs`
full run was stopped part-way. Owner request (2026-10-10): make the prune see scenarios that run a2kay in a child process (`python -m a2kay
serve`, the bridge, the daemon's child, jobsdk), then re-run `owner` and `jobs`. Dry run: reports only, no test
edited. Tree: commit `3aebc79` (the `any-proc` extraction) plus the uncommitted changes to `scripts/prune/`,
built as a snapshot image so concurrent edits to the worktree could not leak into the run.

## How the prune follows the child

- **Coverage.** The contexts run passes `--cov-config=scripts/prune/coverage.toml` instead of pyproject's
  `[tool.coverage.run]`. With pyproject's `patch = ["subprocess"]`, coverage's own `.pth` started a
  context-less tracer in each child first, and an `a2kay serve` child's lines landed in no test (measured: a
  scenario that serves over HTTP got 8 lines in `owner/`, 0 in `serve.py`). Without the patch, pytest-cov's
  `.pth` starts the child's coverage in the context of the test that spawned it (`COV_CORE_CONTEXT`): the same
  scenario then gets 103 lines in `serve.py` and 4,201 in `services/`. `sigterm = true` saves a child's data
  when it is stopped; data files a late child writes after pytest-cov combined are combined by `run.py`.
- **Marks.** `net` and `subprocess` left `exclude_marks` (`scripts/prune/domains.toml`); `model`, `macos` and
  `slow` stay out. Every scenario that starts a child carried `@net @subprocess`, so before this change they
  were neither in the contexts run nor in any mutation run: following the child alone would have changed
  nothing.
- **Mutation.** Nothing to build: `run_mutant` sets `MUTANT_UNDER_TEST` and `PYTHONPATH=<mutants>/src`, every
  spawn site passes `os.environ` on (`serving.py`, `steps/owner.py`, `daemon.py`, `runner._child_env`), and no
  spawn uses `-I` or `-E`. Proof: `a2kay.owner.bridge.x_ensure_up__mutmut_1` (`if not loaded():` → `if
  loaded():`) runs only inside the `a2kay bridge` child of
  `test_with_the_login_item_loaded_but_the_server_down_the_bridge_starts_it_then_gives_up`. With
  `MUTANT_UNDER_TEST` empty the scenario passes; with the mutant live it fails (`the fake "launchctl" log …
  contains 'kickstart' is false`).
- **Plugin order.** In images built today, entry points load `bdd-tags` before `pytest-bdd`, so pytest-bdd's
  `pytest_bdd_apply_tag` (firstresult, last registered runs first) turns `@spec:x` into a marker and
  `--strict-markers` fails collection of all 215 scenarios (84 errors in the contexts run). The host loads
  them the other way round. `run.py` loaded pytest-bdd by name first (`-p no:pytest-bdd -p
  pytest_bdd.plugin`) for this pass. The fix landed in `bdd-tags` 0.1.1 (`tryfirst=True` on its hook) and
  the override is gone from `run.py`.

## Cost

The contexts run, uncached, 12 workers: 45 s with the old marks, 51 s with `net`/`subprocess` in, 48 s with
the children followed as well (pytest's own time; other containers shared the machine). Following the child
costs nothing measurable; the extra scenarios cost about 6 s. Stage B grows with the scenarios added to the
kept set: owner 770 tests per mutant (was 675), 28 min.

## Results (candidate mode)

| domain | candidates | mutants | K | killed by the kept set | L | keepers (functions) | deletable by mutation | third pass: candidates / keepers / deletable |
|---|---|---|---|---|---|---|---|---|
| owner | 57 | 433 | 336 | 257 | 79 | 42 | 11 | 83 / 53 / 25 |
| jobs | 64 | 1139 | 789 | 673 | 116 | 22 | 21 | 84 / 31 / 33 |

Candidates fell because the third pass and the pure-logic cut deleted or merged tests since; the deletable
count is of the tests that are left.

- **jobs: the child mattered.** Of 1,096 mutants in both runs, stage B now kills 216 the kept set could not
  reach before: 157 had no kept test covering them and 59 survived it. They sit in `spoke_client`,
  `jobsdk/main`, `scheduler`, `history`, `runner._execute_job_subprocess`: code that runs in the job child or
  behind the served spoke. L fell from 339 to 116; verify lost nothing.
- **owner: the child did not matter.** Stage B flipped 3 mutants from survived to killed. The 53 keepers of
  the third pass were not caused by invisible children: 22 mutants in `bootstrap/install.py`
  (`_bootstrap_root`, `_load_manifest`, `_pack_dir`, `resolve_pack_chain`) break the import of
  `tests/bootstrap/test_bootstrap.py`, pytest exits 4 in both stages, stage B counts that as lost, and verify then keeps
  every candidate that ran (27 functions today, 34 in the third pass). The remaining 15 keepers kill
  mutants in `owner/daemon.py`'s exit classification, `core/vault/layout.py`, `attach_recipe`, `transport/version`
  and `server_token` that scenarios reach but do not assert on.
- **Open decision:** counting a stage-B collection error as detected (the clean run passed, so the mutant is
  what broke collection) would free most of owner's 27 error-driven keepers. Not changed here.

owner, deletable by mutation (11): `core/vault/test_layout_git_attributes.py::test_text_attachments_keep_git_default_diff_merge_and_line_endings`,
`routers/discovery/test_meta_feedback.py::test_feedback_is_a_write_verb_on_the_meta_router`,
`test_attach_recipe.py::test_snippet_resolves_the_real_instance_token_when_none_is_given`,
`test_client_bridge.py::test_ensure_up_gives_up_after_the_wait`,
`test_owner_bridge_cli.py` (`test_owner_login_item_status_reads_the_users_launchagents`,
`test_status_reports_no_server_with_start_instruction`, `test_token_prints_a_stable_secret`),
`test_owner_daemon.py` (`test_supervise_leaves_version_skew_untouched`, `test_supervise_never_restarts_an_owner_conflict`),
`test_serve_version_skew.py::TestBuildIdentity::test_reflects_the_git_checkout`,
`test_server_token.py::test_token_is_minted_once_and_stable`. Five were kept on judgement in the third pass
(git environment, verb surface, secrets).

jobs, deletable by mutation (21): `services/jobs/test_history.py::test_last_returns_the_most_recent_row`;
`services/jobs/test_loopback_ctx.py` (`test_create_maps_to_entity_create_and_rehydrates`,
`test_link_values_and_unresolved_mentions_rehydrate_to_the_direct_shape`, `test_llm_is_local_and_unaffected_by_the_spoke`);
`services/jobs/test_manifest.py::test_metadata_read_without_execution`;
`services/jobs/test_manifest_resource_limits.py::test_resource_limits_read_without_execution`;
`services/jobs/test_profile_regen.py::test_regen_is_a_noop_without_a_kernel`;
`services/jobs/test_scheduler.py` (`test_due_job_is_dispatched_once_off_loop_and_recorded`, `test_job_without_a_schedule_is_never_dispatched`);
`services/jobs/test_spawner.py` (`test_lease_is_minted_for_the_run_and_revoked_after`, `test_lease_is_revoked_when_the_job_times_out`,
`test_untrusted_vault_is_refused_before_minting_or_spawning`); `services/jobs/test_spawner_args.py`
(`test_lease_still_revoked_on_exit_with_args`, `test_spawner_delivers_args_to_the_job_over_stdin`);
`services/jobs/test_spoke_client.py` (`test_a_return_decodes_to_the_clean_value`, `test_client_version_is_the_running_a2kay`,
`test_invoke_sends_kwargs_under_their_wire_names`); `services/jobs/test_triggers.py::test_trigger_matches`;
`services/llm/test_select_provider.py::test_select_provider_unavailable_translates_to_no_provider`;
`test_spoke_auth.py` (`test_live_lease_passes_through`, `test_revoked_lease_is_401`). Several are leases,
spoke auth or process-boundary tests the third pass kept on judgement.

Catch nothing (candidates that ran against a mutant and killed none): owner 1
(`test_serve_version_skew.py::TestBuildIdentity::test_reflects_the_git_checkout`), jobs 0.

## Full mode

`just prune <d> full` (report in `.prune/<d>-full/`) mutates every line any test covers in the
domain, not only the candidates' lines. Stage A becomes a census: each mutant against every owned unit test
covering it, without `-x`, so each test's kills are known. Stage B runs every mutant the census left to the kept
set. Every report (both modes) lists **catch nothing**: tests that ran against a mutant and killed none
(the candidates in candidate mode, every owned unit test in full mode). The full report adds **behaviour
nothing checks**: surviving mutants grouped by function. A stage-B collection error is not counted as a survivor.

- **owner, full:** 899 mutants; the candidate analysis matches candidate mode (42 keepers, 11 deletable);
  catch nothing 1 (`test_serve_version_skew.py::TestBuildIdentity::test_reflects_the_git_checkout`);
  **233 surviving mutants in 43 functions**. The largest: `owner/daemon.py` (`__init__` 21,
  `_classify_exit` 21, `default_child_command` 16, `_default_spawn` 14), `owner/login_item.install` 13,
  `owner/bridge.py` (`answers` 9, `_launchctl` 8, `build_proxy` 6, `run` 6, `_agents_dir` 6),
  `serve.py` (`build_serve_server` 9, `serve` 8, `default_services` 6), `core/vault/owner_lock.OwnerLock.acquire` 8,
  `owner/attach_recipe.mcp_json_snippet` 8, `core/vault/layout.scaffold_config` 7. Stage B took 89 min with other
  containers on the machine (318 kept tests per mutant: survivors run every one).
- **jobs, full:** stopped in the census (2,174 mutants, about half run). No result.
- **attachments, full** (smoke test of the mode, not asked for): 1,158 mutants, catch nothing 0, 261
  survivors in 36 functions; 39 min with 4 workers.

Full mode is slow where scenarios reach everything: a survivor runs all of its covering kept tests. A
domain-sized run wants an idle machine.
