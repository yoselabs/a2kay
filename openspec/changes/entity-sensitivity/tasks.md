## 1. Tests first

- [ ] 1.1 Marking: base `sensitivity` accepted, unknown level refused; kind and field marks load
- [ ] 1.2 Derivation: containment inherits, links do not; re-mark and move re-derive graph and chunks
- [ ] 1.3 Search pre-filter: restricted chunks that dominate a term do not shorten normal hits
- [ ] 1.4 Surfaces: find (rows, `withheld`, refusal on a withheld `parent`), read (refusal, stubs, body mask, `withheld_fields`), intro, resources, error payloads
- [ ] 1.5 Canary contract: every tool and resource on a canary vault, no opt-in, no canary
- [ ] 1.6 Opt-in: private with reason; restricted accept, decline, no capability (in-process fastmcp client)
- [ ] 1.7 Jobs: an in-process job lists at normal; lowering refused over MCP, raising allowed
- [ ] 1.8 Audit: `exposed` and `consent` filled for a sensitive call, absent otherwise

## 2. Implementation

- [ ] 2.1 `core/sensitivity.py`; base field; kind and field `sensitivity`; meta-schema
- [ ] 2.2 Graph: `sensitivity_own`/`sensitivity_eff`, derive pass, required visibility on the agent reads
- [ ] 2.3 Search: `sens` on chunks, level provider, restamp through `IndexSet`, visibility on ranking reads
- [ ] 2.4 Retrieval, graph leg, entity view, link view, addressing, discovery, resources
- [ ] 2.5 Verb layer: visibility from the principal, the `sensitive` opt-in, elicitation, typed errors
- [ ] 2.6 Jobs as `job:<name>`; the lowering guard; audit v3
- [ ] 2.7 Benchmark ratchet (`sensitivity`), `p05`/`p09` probes; tool-list snapshot re-pinned within 12 KB
- [ ] 2.8 `make check` green; `openspec validate entity-sensitivity --strict`
