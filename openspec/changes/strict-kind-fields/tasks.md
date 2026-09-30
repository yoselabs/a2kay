## 1. Tests first
- [ ] 1.1 An unknown key is refused on write and reported by the doctor; `extra` and server-owned keys are not
- [ ] 1.2 `extra` is inherited by every kind and never indexed as an edge; `base` is not a kind
- [ ] 1.3 A union link accepts each named kind and refuses others; resolution narrows to them
- [ ] 1.4 `children:` drives composition; `required_relations`/`allowed_relations` are meta-schema findings

## 2. Build
- [ ] 2.1 `field_types`: `link[a|b]`, `list[link[a|b]]`; `link_target` becomes a set of kinds
- [ ] 2.2 `core/ontology/base.yml`; `OntologyStore` merges inherited fields
- [ ] 2.3 `undeclared_field` check; server-owned exemption list shared with the store
- [ ] 2.4 `children:` in the meta-schema and `EntityType`; composition, child relations and the indexer read it
- [ ] 2.5 Packs: `required_relations`/`allowed_relations` → `children:`; `person → profile` → a link field
- [ ] 2.6 Spec text naming `required_relations`/`allowed_relations` in bootstrap-ontology, discovery-handshake, entity-crud, register-kind and stage-kind moves to `children:`

## 3. Done
- [ ] 3.1 `openspec validate strict-kind-fields --strict`; `make check`
