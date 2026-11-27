# Test pruning and test lineage: what was learned (digest)

The tools were `scripts/prune/` (mutation prune), `scripts/lineage/` (test lineage, per-change shape report) and their recipes
`just prune`, `just lineage`, `just change-report`. They ran October 2026 and were removed 2026-11-27 (nothing changed in them
after 2026-10-21 but pin bumps). Full method and numbers stay in `test-pruning-method.md`, `unit-prune-ledger.md` and `test-merge-and-complexity.md`;
the code is in git history at commit `387b429e` (prune) and `c15ac4f9` (lineage).

- **Method (prune).** Per-test coverage contexts pick candidate duplicates; mutmut only *generates* mutants (on lines the domain's tests cover); each mutant runs against only the tests whose coverage reaches its line; only exit 1 is a kill. A test is deletable when the mutants it kills (set K) are all killed by the tests that stay. Coverage alone proved nothing: 447 of 524 `entities` unit tests had every line covered by other tests.
- **Result (prune).** Seven domains pruned (surface, attachments, history, jobs, owner, entities, index): functions 2,007 → 1,794, lines 38,050 → 36,984 (commit `387b429e`), killed mutants equal before and after in every domain.
- **Result (merge).** `parametrize` did not shrink test bodies: 4 AST-identical pairs in 1,765 functions. Helpers and fixtures were the lever, not bodies.
- **Result (lineage).** 81% of unit tests have a mechanically derivable act target (the last `src` call before the first assert); 32 functions were the target of 711 tests (54%). Mixed-concern functions did not multiply tests: ρ(complexity, tests reaching) = +0.10; fan-out of 15 or more collaborators was the only concentrated signal.
- **Result (change-report).** As a gate it would have failed 7 of the last 16 `src` commits (44%, 19 flags), so it only ever reported.
- **Why removed.** Behaviour tests moved to the use-case layer (ADR 0047); the unit layer is small; the prune needed a Linux container and a per-run cache, and a pass on the whole suite is a research run, not a gate. `.lineage/` was never committed and no gate or test read it.
- **To redo it.** Check out `387b429e`, run `just prune <domain>` in a copy of the tree; expect a day of setup, not minutes.
