## 1. Field grammar and inline kinds
- [x] 1.1 Tests: `FieldSpec` parses `link[…]`, `list[link[…]]`, `list[<kind>]`, `enum[a < b]`, `default`
- [x] 1.2 Tests: inline kinds load into `inline_kinds`, expand into owning fields, never persist the expansion; `statement` is core
- [x] 1.3 Tests: meta-schema accepts the new grammar, `storage`/`key`, and reports `supports_statements` / `default_strength`
- [x] 1.4 Implement; delete `STATEMENTS_FIELD`, `apply_conventions`, `supports_statements`, `default_strength`

## 2. Validation
- [x] 2.1 Tests: `link_format` and `link_target` block a write; a missing target does not
- [x] 2.2 Implement in `field_schema` / `validate_entity`

## 3. Graph
- [x] 3.1 Tests: link fields and inline items emit edges named after the field; defaults become properties; no `basis`
- [x] 3.2 Implement generically; delete `STATEMENT_RELATIONS`, `derive_statement_basis`, `core/basis.py`, `_effective_strength`
- [x] 3.3 Migration step forcing full re-derivation
- [x] 3.4 Search chunks and schema suggestions read inline items generically

## 4. Evidence verification
- [x] 4.1 Tests: "open" from `evidence` edges; queue drains when evidence binds
- [x] 4.2 Implement

## 5. Packs and docs
- [x] 5.1 Rewrite kernel and k packs; constitution states the basis rule
- [x] 5.2 Glossary; ADR 0038
- [x] 5.3 `openspec validate links-in-ontology --strict`; `make check`
