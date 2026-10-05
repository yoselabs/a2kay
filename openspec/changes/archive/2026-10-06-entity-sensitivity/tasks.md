## 1. Tests first

- [x] 1.1 Marking: base `sensitivity` accepted, unknown level refused; kind and field marks load
- [x] 1.2 Derivation: containment inherits, links do not; re-mark and move re-derive graph and chunks
- [x] 1.3 Search pre-filter: restricted chunks that dominate a term do not shorten normal hits
- [x] 1.4 Surfaces: find (rows, `withheld`, refusal on a withheld `parent`), read (refusal, stubs, body mask, `withheld_fields`), intro, resources, error payloads
- [x] 1.5 Canary contract: every tool and resource on a canary vault, no opt-in, no canary
- [x] 1.6 Opt-in: private with reason; restricted accept, decline, no capability (in-process fastmcp client)
- [x] 1.7 Jobs: an in-process job lists at normal; lowering refused over MCP, raising allowed
- [x] 1.8 Audit: `exposed` and `consent` filled for a sensitive call, absent otherwise

## 2. Implementation

- [x] 2.1 `core/sensitivity.py`; base field; kind and field `sensitivity`; meta-schema
- [x] 2.2 Graph: `sensitivity_own`/`sensitivity_eff`, derive pass, required visibility on the agent reads
- [x] 2.3 Search: `sens` on chunks, level provider, restamp through `IndexSet`, visibility on ranking reads
- [x] 2.4 Retrieval, graph leg, entity view, link view, addressing, discovery, resources
- [x] 2.5 Verb layer: visibility from the principal, the `sensitive` opt-in, elicitation, typed errors
- [x] 2.6 Jobs as `job:<name>`; the lowering guard; audit v3
- [x] 2.7 Benchmark ratchet (`sensitivity`), `p05`/`p09` probes; tool-list snapshot re-pinned within 12 KB
- [x] 2.8 `make check` green; `openspec validate entity-sensitivity --strict`
