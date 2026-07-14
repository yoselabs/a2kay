# Tasks — register / journal / stage kinds

Tests-first (AGENTS.md §2). Each kind's spec scenarios become the failing tests before
the YAML/engine work. `make check` green + a fresh `index_vault` clean is the gate.

## 1. register + register_item kinds

- [ ] 1.1 Write failing tests for the register-kind spec scenarios: register created under a
      project (path `.../registers/{slug}/README.md`); register_item nested with `{n:04}`
      ordinals; ordinals never reused after delete; `item_kind` query returns matching
      registers; out-of-vocab item `status` validates clean (no enum enforcement).
- [ ] 1.2 Add `register.yml` (container, `{parent_path}/registers/{slug}/README.md`, fields incl.
      `item_kind`/`status_vocab`, `allowed_relations: [register_item 0..n]`) + `register.md` template.
- [ ] 1.3 Add `register_item.yml` (leaf, `{parent_path}/{n:04}-{slug}.md`, `status` field,
      `supports_statements: true`, reuse decision's ordinal id-authority) + template.
- [ ] 1.4 Add `register` to the composition of `project`, `research`, `stage` (allowed_relations).
- [ ] 1.5 Confirm the engine does NOT enum-validate item `status` against `status_vocab`.

## 2. journal kind

- [ ] 2.1 Write failing tests: journal created for a date lands at `journal/{yyyy}/{mm}/{slug}.md`;
      path reverse_matches (parent_path/yyyy/mm/slug recaptured, identified as `journal`);
      duplicate date under same parent fails with id-collision (idempotent).
- [ ] 2.2 Add `journal.yml` (leaf, `{parent_path}/journal/{yyyy}/{mm}/{slug}.md`, `supports_statements`)
      + `journal.md` template.
- [ ] 2.3 In the journal create path, derive `yyyy`/`mm` from the UTC date id and thread them as
      pattern args (no core `file_pattern` change — `{yyyy}`/`{mm}` are valid placeholder names).
- [ ] 2.4 Verify `file_pattern.reverse_match` handles the two extra nested segments; add a
      round-trip test alongside the existing nested-pattern (`decisions/{n:04}-{slug}`) coverage.
- [ ] 2.5 Add `journal` to the composition of `project`, `research`, `stage`.

## 3. stage kind

- [ ] 3.1 Write failing tests: stage created under project and under research; a `decision` nests
      inside a stage (`stages/{slug}/decisions/{n:04}-...`); stage-in-stage rejected (not in
      stage's allowed_relations).
- [ ] 3.2 Add `stage.yml` (container, `{parent_path}/stages/{slug}/README.md`, `allowed_relations`
      = decision/signal/artifact/scoping_doc/register/journal — NOT stage) + `stage.md` template.
- [ ] 3.3 Add `stage` to `project.yml` and `research.yml` `allowed_relations` (0..n).
- [ ] 3.4 Hard-rule the one-level cap in `stage`'s `when_to_use` prose ("when in doubt, project
      root; a stage holds only what was born in that phase").

## 4. Transitive containment query

- [ ] 4.1 Write failing tests for the graph-index MODIFIED requirement: `contains(project)` rolls
      up through a stage to its decisions (default transitive); one-level mode returns only the
      stage; a 3-level case (project → stage → register → register_item) is reachable.
- [ ] 4.2 Implement transitive `contains` as a bounded recursive CTE over `contained_in` in
      `graph_store`; add a one-level opt-out param.
- [ ] 4.3 Make `graph_query(parent=…)` default to transitive; wire the opt-out through the router.
- [ ] 4.4 Audit existing `contains`/`parent` callers (reconciler sweep, entity helpers, routers);
      confirm none rely on strictly-one-level behavior, or pass the opt-out where they do.

## 5. Gate

- [ ] 5.1 `make check` green (no carve-outs) — all new scenario tests pass.
- [ ] 5.2 Fresh `index_vault` on the real vault stays clean; `graph_validate_vault` shows no new
      real broken_refs (modulo the known evidence-string quirk).
- [ ] 5.3 Manual smoke: create a register + item, a journal entry, a stage with a nested decision;
      confirm transitive `graph_query(parent=project)` returns the nested decision.
