## 1. Bundled kinds

- [x] 1.1 Tests first: an ongoing open research filters as `@open`; `verdict` on research is refused; a claim row in `find(parent=…)` carries `status`. Verify: they fail before 1.2
- [x] 1.2 Edit `bootstrap/packs/{kernel,k}/ontology/research.yml` and `bootstrap/packs/kernel/ontology/{claim,question,option,probe}.yml`; update `tests/test_content_homes.py` and `tests/routers/test_doctor_content.py`. Verify: 1.1 passes

## 2. The owner's vault

- [x] 2.1 Stop the daemon; `a2kay ontology update` for claim, question, option, probe (`summary`) and claim guidance, then research (guidance, optional `horizon`; full `fields` list, since a patch replaces the list); restart. Verify: `validate_vault` shows no new finding; `describe research` shows the guidance
- [x] 2.2 Measure (Q11): answer "what do we know about <topic>" for one research with claims through the CLI/MCP; count calls. More than 2 → file a bead for `read` listing children. Done: 2 calls (find text → research/326; find parent=research/326 type=claim) returned all 25 claims with status; no bead

## 3. Close

- [x] 3.1 `make check` green: 3235 passed
- [x] 3.2 `docs/glossary.md`: research (Findings first, horizon), probe ("research wave" wording), horizon (research too)
- [x] 3.3 Beads: close a2kay-k7xv (study done); comment a2kay-4865 with the status remap table, `horizon: ongoing` for the 2 "live" researches, the verdict → `## Findings` move, and the `status` enum to register after the remap
