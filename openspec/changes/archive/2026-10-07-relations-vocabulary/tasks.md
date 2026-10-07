Tests-first (AGENTS.md §2). `make check` green at the end.

## 1. Base link fields

- [x] 1.1 Test: a base link field (`related`, `derived_from`) on a kind that does not declare
      it binds as an edge named after the field.
- [x] 1.2 Test: question `about` (now inherited) still makes both claims list the question.
- [x] 1.3 `base.yml` gains `about`, `related`, `derived_from`; claim, signal, question, capture,
      artifact, register_item drop their own `about`.
- [x] 1.4 `graph_indexer._index_edges_for` skips an inherited field only when it is not a link.

## 2. Renames

- [x] 2.1 Test: option `evidence` / `counter_evidence`, decision `evidence` accepted and typed;
      `supported_by`, `undermined_by`, `based_on`, claim `refuted_by`, signal `evidence`
      refused as `undeclared_field`.
- [x] 2.2 Test: a refuted claim with `counter_evidence` validates; without it is refused.
- [x] 2.3 Rename in option, decision; remove from claim, signal; update guidance and the claim
      condition.

## 3. New fields

- [x] 3.1 Test: question `blocks` accepts an option and refuses a signal (`link_target`).
- [x] 3.2 Test: k company `relationship` accepts `client`, refuses `friend`; company `tags` is
      refused; person `location` accepted.
- [x] 3.3 Add question `blocks`, person `location` (kernel and k), company `relationship`;
      drop company `tags`.

## 4. Readers

- [x] 4.1 Specs, glossary and tests that named the old fields.
- [x] 4.2 `openspec validate relations-vocabulary --strict`; `make check`.
