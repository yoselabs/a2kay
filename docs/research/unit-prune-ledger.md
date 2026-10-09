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
