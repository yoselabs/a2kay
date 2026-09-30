## 1. Tests first
- [x] 1.1 A timeline written as a field is refused (`relation_as_field`); the doctor reports one on disk
- [x] 1.2 A required link relation is a frontmatter check; a child relation is not
- [x] 1.3 The indexer emits no `timeline` edge from a `timeline:` key; a link relation still does

## 2. Build
- [x] 2.1 `EntityType.child_relations(schemas)`: relations whose target is placed inside the parent
- [x] 2.2 Validation: `relation_as_field` (block); `required_relation` split by child vs link
- [x] 2.3 `missing_children` counts child relations only; indexer reads link relations only

## 3. Done
- [x] 3.1 `openspec validate one-way-to-store-children --strict`; `make check`; doctor on kay-vault
