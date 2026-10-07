## Why

The bundled kinds spell the same relation several ways: an option "rests on" claims in
`supported_by`, a decision in `based_on`, a claim in `evidence`; a claim is knocked down by
`refuted_by` or `counter_evidence`; a signal's provenance sits in a field also called
`evidence`. Generic relations — what an entity is about, what it relates to, where it came
from — exist only on the kinds that happened to declare them, so the stranded K keys
(`project`, `cluster`, `capability`, `related`, `sources`) have no declared home on most
kinds and stay in `extra`, outside the graph (docs/design/ontology-relations.md §2).

## What Changes

- `base` gains three link fields every kind inherits, each `list[link[any]]`, optional:
  `about` (what it is about or serves), `related` (see also, no direction claimed),
  `derived_from` (where it came from: made from, or said in). Kinds whose own `about` was
  the same declaration drop it.
- An inherited link field is an edge named after the field, like a declared one. The graph
  indexer skipped every inherited field; it now skips only inherited non-link fields
  (`extra` stays free-form).
- One spelling of "rests on", on the entity that concludes:
  - **BREAKING** option `supported_by` → `evidence`, `undermined_by` → `counter_evidence`.
  - **BREAKING** decision `based_on` → `evidence`.
  - **BREAKING** signal `evidence` removed; provenance is the base `derived_from`.
  - **BREAKING** claim `refuted_by` removed; a refuted claim carries `counter_evidence`.
- New fields: question `blocks` (`list[link[option|claim|decision]]`); person `location`
  (string, kernel and k); k company `relationship` (`client | partner | vendor | prospect`).
- **BREAKING** k company `tags` removed (person `tags` stays).

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `ontology-engine`: base gains `about`, `related`, `derived_from`; an inherited link field
  is an edge; the refuted-claim condition example names `counter_evidence` only.
- `claim-kind`: `refuted_by` removed; a refuted claim needs `counter_evidence`.
- `option-kind`: `evidence` / `counter_evidence` replace `supported_by` / `undermined_by`.
- `signal-kind`: `evidence` removed; provenance in `derived_from`.
- `question-kind`: `blocks`.
- `bootstrap-ontology`: decision `evidence` replaces `based_on`; person `location`.
- `ontology-packs`: k company `relationship`, no `tags`; k person `location`.

## Impact

- Packs: `src/a2kay/bootstrap/core/base.yml`, kernel `claim`, `signal`, `question`, `option`,
  `decision`, `person`, `capture`, `artifact`, `register_item`; k `company`, `person`.
- Code: `services/graph_indexer._index_edges_for` (inherited link fields emit edges).
- Vaults: an installed vault keeps its own kind files until the packs are reinstalled; an
  entity written with an old name is refused there as `undeclared_field` once it is.
  Moving existing values to the new names is a vault migration, not part of this change.
- `bootstrap/jobs/match_evidence.py` reads `evidence` edges from claims only (it filters on
  the source being an open claim), so option and decision `evidence` edges do not reach it.
