## 1. Tests first

- [ ] 1.1 Packs: call `people`/`companies`/`projects` are link lists making typed edges; `participants` stays text; research `verdict`/`tags`, project `tags` accepted; bundled `time:` keys pinned
- [ ] 1.2 Store: `restamp` on both adapters moves only the given stamps; no verb or tool exposes it; `update` with `created` stays refused
- [ ] 1.3 Doctor: a positive and a negative fixture per check (`title_missing`, `title_markup`, `path_link`, `link_label_mismatch`, `duplicate_entity`, `known_key_in_extra`), counted in `summary`
- [ ] 1.4 Lift plan: each step on a fictional vault and K tree (aliases + collisions, dates + git first-add, attendees, titles, duplicates + survivor, dead links)
- [ ] 1.5 Lift CLI: a dry run leaves the vault and K trees byte-identical and writes only the report; `--apply --step` writes one step as one commit; attendees apply refuses on a string-typed vault ontology

## 2. Implementation

- [ ] 2.1 Pack fields (kernel + k)
- [ ] 2.2 `EntityStore.restamp` (protocol, vault store, memory store)
- [ ] 2.3 `CheckName` + default severities; `services/content_checks.py`; doctor wires them
- [ ] 2.4 `services/migration/lift.py` (plan) and `k_history` first-add reader
- [ ] 2.5 `cli/migration_lift.py` + `a2kay-migrate lift`
- [ ] 2.6 Dry run against a copy of the real vault, report outside the repo
- [ ] 2.7 `make check` green; `openspec validate content-homes --strict`
