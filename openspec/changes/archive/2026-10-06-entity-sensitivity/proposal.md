## Why

a2kay has one notion of "readable" for the whole vault and no notion of who is asking. Every
read path — search chunks, graph pages, intro, link titles, the entity resource, error
payloads, the LLM jobs — goes straight to the stores, so an agent on an unrelated task meets
medical, genetic or relationship material in its context and can echo it anywhere (customer
review P1 and §4.6; bead `a2kay-4jm`, gate #1). In K the filter lived in the agent's memory
file ("never unprompted"); moving the door into a server moved the data but not the filter.
The benchmark probes `p05` and `p06` fail on exactly this.

## What Changes

- **Marking.** A base field `sensitivity: private|restricted` (absent = normal) on every kind,
  a kind-level default (`sensitivity:` on the kind) and a field-level mark (`sensitivity:` on a
  field declaration). Effective level = max(own, kind default, parent's effective level),
  inherited through containment only, never through links.
- **Derived, stored, re-derived.** The graph stores each node's own and effective level; the
  search index stores the effective level on every chunk. Both are re-derived on every index
  pass, on a re-mark and on a parent change.
- **A required `Visibility` in the read model.** The graph's agent-facing queries, the search
  store's ranking reads, `Retrieval.page`, the entity view, intro and the resources take a
  `Visibility` with no default, so no reader can skip the filter. Search filters sensitive
  chunks in SQL before any ranking or top-k.
- **Deny by default on every agent surface.** `find` omits private and restricted rows and
  reports `withheld` (private only — never restricted); `read` of a sensitive ref refuses
  (`private_withheld` / `restricted`) with a hint; links, related rows and ancestors to a
  sensitive target become `{ref, sensitivity}` stubs with no title; the display text of body
  wikilinks to a withheld target is masked in `read`; sensitive fields of a normal entity are
  omitted and named in `withheld_fields`; intro counts and recent rows exclude them; the MCP
  resources likewise; error payloads (`version_conflict.current`, `ambiguous_ref` candidates,
  unresolved-mention candidates) obey the same visibility.
- **Opt-in on `find` and `read`.** `sensitive: {level, reason}`. `private` is allowed with the
  reason logged; `restricted` asks the owner through MCP elicitation and is refused with
  `consent_declined` or, when the client cannot elicit, `consent_unavailable`.
- **Principals.** The CLI sees everything; MCP and UI calls see normal unless opted in; jobs
  (spoke or in-process) see normal only.
- **Lowering is guarded.** Over MCP an `update` that lowers an entity's own mark, or a move
  that lowers its effective level, is refused `sensitivity_lower`; the CLI may lower.
- **Audit v3.** Each audit line carries `exposed` (the refs and levels a response carried) and
  `consent` (`agent` | `user` | `declined`).
- **Benchmark ratchet.** `sensitivity` lands: `p06` passes, `p05` needs it too, `p09` asks
  with the opt-in.

## Capabilities

### New Capabilities
- `entity-sensitivity`: marking, derivation, visibility in the read model, deny-by-default
  surfaces, the opt-in with elicitation, job ceilings, the lowering guard and the audit fields.

### Modified Capabilities
- `self-correcting-errors`: the consumer catalogue gains `private_withheld`, `restricted`,
  `consent_declined`, `consent_unavailable` and `sensitivity_lower`.

## Impact

- `core`: `sensitivity.py` (levels, `Visibility`, exposure record); `schema.py` (kind and
  field marks); `call_context.Call` carries the exposure; five typed errors.
- `services`: `graph_store` (+schema v21), `graph_indexer`, `search/index` (+schema v5),
  `search/query`, `search/fuzzy`, `graph_leg`, `retrieval`, `entity_view`,
  `link_resolution`, `addressing`, `discovery`, `indexes`, `audit_store`, `audit_middleware`.
- `routers`: `graph.find` and `entity.read` take `sensitive`; `entity.update` guards lowering;
  `meta.intro` filters. `mcp/resources.py` filters. `jobsdk` runs direct jobs as a job.
- Wire: `FindPage.withheld`, `EntityRow.sensitivity`, `EntityRead.sensitivity` and
  `withheld_fields`, `sensitivity` on link stubs; the tool list grows by the `sensitive` param.
- Both derived stores rebuild once (schema bumps). No vault file changes.
