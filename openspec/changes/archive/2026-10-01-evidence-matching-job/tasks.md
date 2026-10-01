## 1. Tests first
- [x] 1.1 The job asks per pair, applies accept/reject with a keyed update, deletes the ask, never re-asks
- [x] 1.2 Coalesced reactive runs
- [x] 1.3 `statement` comes from the kernel pack; `pack="none"` has none
## 2. Build
- [x] 2.1 `bootstrap/jobs/match_evidence.py` on `ctx.graph.edges`, `ctx.search`, asks
- [x] 2.2 Scheduler coalescing
- [x] 2.3 Run beside the service on kay-vault; compare what each would ask
- [x] 2.4 Delete the service, table (graph schema v17), admin verbs, `verification` section, `pending_evidence`
- [x] 2.5 `statement.yml` to the kernel pack; `CORE_KINDS`; refresh vault copies
## 3. Done
- [x] 3.1 `openspec validate evidence-matching-job --strict`; `make check`; doctor on kay-vault
